package netw

import (
	"bufio"
	"context"
	"fmt"
	"net"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"hostswap/internal/profile"
)

// Needs real frp binaries: HOSTSWAP_FRP_DIR=/path/to/frp_x_linux_amd64 go test ./internal/netw -run Relay -v
// frps binds game ports on 127.0.0.2 so they don't clash with the "game" on 127.0.0.1.
func TestRelayCarriesTCPAndUDP(t *testing.T) {
	dir := os.Getenv("HOSTSWAP_FRP_DIR")
	if dir == "" {
		t.Skip("HOSTSWAP_FRP_DIR not set")
	}
	const token, bindPort, tcpPort, udpPort = "test-token-123", 17600, 25998, 25997
	work := t.TempDir()
	frpsCfg := filepath.Join(work, "frps.toml")
	os.WriteFile(frpsCfg, []byte(fmt.Sprintf("bindAddr = \"127.0.0.1\"\nbindPort = %d\nproxyBindAddr = \"127.0.0.2\"\nauth.method = \"token\"\nauth.token = %q\n", bindPort, token)), 0o600)
	frps := exec.Command(filepath.Join(dir, "frps"), "-c", frpsCfg)
	if err := frps.Start(); err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { frps.Process.Kill(); frps.Wait() })
	time.Sleep(500 * time.Millisecond)

	// The "game server": TCP and UDP echo on 127.0.0.1.
	tl, err := net.Listen("tcp", fmt.Sprintf("127.0.0.1:%d", tcpPort))
	if err != nil {
		t.Fatal(err)
	}
	defer tl.Close()
	go func() {
		for {
			c, err := tl.Accept()
			if err != nil {
				return
			}
			go func() {
				defer c.Close()
				line, _ := bufio.NewReader(c).ReadString('\n')
				c.Write([]byte("echo:" + line))
			}()
		}
	}()
	ul, err := net.ListenPacket("udp", fmt.Sprintf("127.0.0.1:%d", udpPort))
	if err != nil {
		t.Fatal(err)
	}
	defer ul.Close()
	go func() {
		buf := make([]byte, 1500)
		for {
			n, addr, err := ul.ReadFrom(buf)
			if err != nil {
				return
			}
			ul.WriteTo(append([]byte("echo:"), buf[:n]...), addr)
		}
	}()

	cfg := RelayConfig{Enabled: true, ServerAddr: "127.0.0.1", ServerPort: bindPort, Token: token, FrpcPath: filepath.Join(dir, "frpc")}
	ports := []profile.Port{{Port: tcpPort, Proto: "tcp"}, {Port: udpPort, Proto: "udp"}}

	bad := cfg
	bad.Token = "wrong"
	if _, err := StartRelay(context.Background(), bad, "game", ports, work); err == nil {
		t.Fatal("wrong token must fail")
	}

	r, err := StartRelay(context.Background(), cfg, "game", ports, work)
	if err != nil {
		t.Fatal(err)
	}
	defer r.Stop()
	if _, err := os.Stat(filepath.Join(work, "frpc-game.toml")); !os.IsNotExist(err) {
		t.Fatal("frpc config holds the token and should be deleted once frpc has started")
	}

	c, err := net.DialTimeout("tcp", fmt.Sprintf("127.0.0.2:%d", tcpPort), 3*time.Second)
	if err != nil {
		t.Fatal(err)
	}
	c.SetDeadline(time.Now().Add(5 * time.Second))
	c.Write([]byte("hello tcp\n"))
	got, _ := bufio.NewReader(c).ReadString('\n')
	c.Close()
	if strings.TrimSpace(got) != "echo:hello tcp" {
		t.Fatalf("tcp through relay got %q", got)
	}

	u, err := net.Dial("udp", fmt.Sprintf("127.0.0.2:%d", udpPort))
	if err != nil {
		t.Fatal(err)
	}
	defer u.Close()
	buf := make([]byte, 100)
	var n int
	for i := 0; i < 10 && n == 0; i++ { // UDP: retry a few times while the proxy warms up
		u.Write([]byte("hello udp"))
		u.SetReadDeadline(time.Now().Add(500 * time.Millisecond))
		n, _ = u.Read(buf)
	}
	if string(buf[:n]) != "echo:hello udp" {
		t.Fatalf("udp through relay got %q", buf[:n])
	}

	r.Stop()
	if r.Alive() {
		t.Fatal("frpc should be stopped")
	}
}
