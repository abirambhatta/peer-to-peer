// Package proc starts a game or server and tracks when it has finished.
package proc

import (
	"bufio"
	"context"
	"errors"
	"fmt"
	"io"
	"os"
	"os/exec"
	"strings"
	"sync"
	"time"

	"github.com/shirou/gopsutil/v4/process"

	"hostswap/internal/profile"
)

type Runner struct {
	cmd     *exec.Cmd
	stdin   io.WriteCloser
	done    chan struct{}
	waitFor []string

	mu  sync.Mutex
	out []string
}

// Running returns which of the given process names are running right now.
func Running(names []string) []string {
	if len(names) == 0 {
		return nil
	}
	want := map[string]string{}
	for _, n := range names {
		want[strings.ToLower(n)] = n
	}
	ps, err := process.Processes()
	if err != nil {
		return nil
	}
	var found []string
	seen := map[string]bool{}
	for _, p := range ps {
		n, err := p.Name()
		if err != nil {
			continue
		}
		if orig, ok := want[strings.ToLower(n)]; ok && !seen[orig] {
			seen[orig] = true
			found = append(found, orig)
		}
	}
	return found
}

// Start launches the profile's program (or opens its URL, e.g. steam://...).
func Start(r *profile.Resolved, logPath string) (*Runner, error) {
	run := &Runner{done: make(chan struct{}), waitFor: r.Launch.WaitProcess}
	if strings.Contains(r.Exe, "://") {
		if len(r.Launch.WaitProcess) == 0 {
			return nil, errors.New("profile opens a URL but has no wait_process to track the game")
		}
		if err := OpenURL(r.Exe); err != nil {
			return nil, err
		}
		close(run.done)
		return run, nil
	}
	cmd := exec.Command(r.Exe, r.Args...)
	cmd.Dir = r.Cwd
	setProcAttrs(cmd)
	logf, err := os.OpenFile(logPath, os.O_CREATE|os.O_WRONLY|os.O_APPEND, 0o644)
	if err != nil {
		return nil, err
	}
	pr, pw := io.Pipe()
	cmd.Stdout, cmd.Stderr = pw, pw
	if len(r.Launch.StopStdin)+len(r.Launch.SnapshotBefore) > 0 {
		if run.stdin, err = cmd.StdinPipe(); err != nil {
			logf.Close()
			return nil, err
		}
	}
	if err := cmd.Start(); err != nil {
		logf.Close()
		return nil, fmt.Errorf("could not start %s: %w", r.Exe, err)
	}
	run.cmd = cmd
	go func() {
		sc := bufio.NewScanner(pr)
		sc.Buffer(make([]byte, 64*1024), 1024*1024)
		for sc.Scan() {
			line := sc.Text()
			fmt.Fprintln(logf, line)
			run.mu.Lock()
			run.out = append(run.out, line)
			if len(run.out) > 300 {
				run.out = run.out[len(run.out)-300:]
			}
			run.mu.Unlock()
		}
		logf.Close()
	}()
	go func() { cmd.Wait(); pw.Close(); close(run.done) }()
	return run, nil
}

// CanSend reports whether console commands can be sent.
func (r *Runner) CanSend() bool { return r.stdin != nil }

func (r *Runner) Send(line string) error {
	if r.stdin == nil {
		return errors.New("this game's console is not controllable")
	}
	_, err := io.WriteString(r.stdin, line+"\n")
	return err
}

func (r *Runner) Output() []string {
	r.mu.Lock()
	defer r.mu.Unlock()
	return append([]string(nil), r.out...)
}

// Kill force-stops the launched program and its children.
func (r *Runner) Kill() error {
	if r.cmd != nil && r.cmd.Process != nil {
		return killTree(r.cmd.Process.Pid)
	}
	return errors.New("the game was started through a launcher; close it from the game")
}

// Wait blocks until the hosted game/server has fully exited. With wait
// process names it first waits for one to appear (up to appearTimeout), then
// for all of them to be gone.
func (r *Runner) Wait(ctx context.Context, appearTimeout, poll time.Duration, phase func(string)) error {
	if len(r.waitFor) == 0 {
		select {
		case <-r.done:
			return nil
		case <-ctx.Done():
			return ctx.Err()
		}
	}
	phase("waiting for the game to start")
	deadline := time.Now().Add(appearTimeout)
	for len(Running(r.waitFor)) == 0 {
		if time.Now().After(deadline) {
			return fmt.Errorf("the game never started (looked for %s)", strings.Join(r.waitFor, ", "))
		}
		select {
		case <-ctx.Done():
			return ctx.Err()
		case <-time.After(poll):
		}
	}
	phase("running")
	for len(Running(r.waitFor)) > 0 {
		select {
		case <-ctx.Done():
			return ctx.Err()
		case <-time.After(poll):
		}
	}
	return nil
}
