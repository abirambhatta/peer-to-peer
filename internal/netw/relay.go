package netw

import (
	"bufio"
	"context"
	"errors"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"strconv"
	"strings"
	"sync"
	"time"

	"hostswap/internal/profile"
)

// RelayConfig points at the group's frp server (frps). Friends always join at
// PublicHost:<game port>, whoever is hosting.
type RelayConfig struct {
	Enabled    bool   `json:"enabled"`
	ServerAddr string `json:"server_addr"`
	ServerPort int    `json:"server_port"`
	Token      string `json:"token"`
	PublicHost string `json:"public_host,omitempty"` // defaults to ServerAddr
	FrpcPath   string `json:"frpc_path,omitempty"`   // defaults to frpc(.exe) next to HostSwap
}

func (c RelayConfig) Host() string {
	if c.PublicHost != "" {
		return c.PublicHost
	}
	return c.ServerAddr
}

type Relay struct {
	cmd  *exec.Cmd
	done chan struct{}
	mu   sync.Mutex
	log  []string
}

// FrpcConfig renders the frpc TOML config for the game's ports.
func FrpcConfig(c RelayConfig, gameID string, ports []profile.Port) string {
	var b strings.Builder
	q := strconv.Quote
	fmt.Fprintf(&b, "serverAddr = %s\nserverPort = %d\n", q(c.ServerAddr), c.ServerPort)
	fmt.Fprintf(&b, "auth.method = \"token\"\nauth.token = %s\n", q(c.Token))
	b.WriteString("loginFailExit = true\nlog.to = \"console\"\nlog.level = \"info\"\n")
	for _, p := range ports {
		fmt.Fprintf(&b, "\n[[proxies]]\nname = %s\ntype = %s\nlocalIP = \"127.0.0.1\"\nlocalPort = %d\nremotePort = %d\n",
			q(fmt.Sprintf("hostswap-%s-%d-%s", gameID, p.Port, p.Proto)), q(p.Proto), p.Port, p.Port)
	}
	return b.String()
}

func defaultFrpc() string {
	exe, err := os.Executable()
	if err != nil {
		return "frpc"
	}
	name := "frpc"
	if filepath.Ext(exe) == ".exe" {
		name = "frpc.exe"
	}
	return filepath.Join(filepath.Dir(exe), name)
}

// StartRelay launches frpc and waits until every port is live on the relay.
func StartRelay(ctx context.Context, c RelayConfig, gameID string, ports []profile.Port, workDir string) (*Relay, error) {
	if c.ServerAddr == "" || c.ServerPort == 0 || c.Token == "" {
		return nil, errors.New("relay is missing server address, port or token")
	}
	frpc := c.FrpcPath
	if frpc == "" {
		frpc = defaultFrpc()
	}
	if _, err := os.Stat(frpc); err != nil {
		if p, lerr := exec.LookPath(frpc); lerr == nil {
			frpc = p
		} else {
			return nil, fmt.Errorf("frpc not found at %s (put frpc.exe next to hostswap.exe)", frpc)
		}
	}
	if err := os.MkdirAll(workDir, 0o700); err != nil {
		return nil, err
	}
	cfgPath := filepath.Join(workDir, "frpc-"+gameID+".toml")
	if err := os.WriteFile(cfgPath, []byte(FrpcConfig(c, gameID, ports)), 0o600); err != nil {
		return nil, err
	}
	cmd := exec.Command(frpc, "-c", cfgPath)
	hideWindow(cmd)
	pr, pw := io.Pipe()
	cmd.Stdout, cmd.Stderr = pw, pw
	if err := cmd.Start(); err != nil {
		return nil, err
	}
	r := &Relay{cmd: cmd, done: make(chan struct{})}
	go func() { cmd.Wait(); pw.Close(); close(r.done) }()

	ready := make(chan error, 1)
	go func() {
		ok := 0
		sc := bufio.NewScanner(pr)
		for sc.Scan() {
			line := sc.Text()
			r.mu.Lock()
			r.log = append(r.log, line)
			if len(r.log) > 200 {
				r.log = r.log[1:]
			}
			r.mu.Unlock()
			switch {
			case strings.Contains(line, "start proxy success"):
				ok++
				if ok == len(ports) {
					ready <- nil
				}
			case strings.Contains(line, "start error"), strings.Contains(line, "login to the server failed"),
				strings.Contains(line, "authorization failed"), strings.Contains(line, "port not allowed"):
				select {
				case ready <- errors.New(line):
				default:
				}
			}
		}
		select {
		case ready <- errors.New("frpc exited"):
		default:
		}
	}()
	select {
	case err := <-ready:
		if err != nil {
			r.Stop()
			return nil, fmt.Errorf("relay failed: %w", err)
		}
		_ = os.Remove(cfgPath) // contains the token; frpc has already read it
		return r, nil
	case <-time.After(20 * time.Second):
		r.Stop()
		return nil, errors.New("relay did not come up within 20s (is the relay server running and reachable?)")
	case <-ctx.Done():
		r.Stop()
		return nil, ctx.Err()
	}
}

// Alive reports whether frpc is still running.
func (r *Relay) Alive() bool {
	select {
	case <-r.done:
		return false
	default:
		return true
	}
}

func (r *Relay) Stop() {
	if r == nil || r.cmd.Process == nil {
		return
	}
	_ = r.cmd.Process.Kill()
	select {
	case <-r.done:
	case <-time.After(5 * time.Second):
	}
}
