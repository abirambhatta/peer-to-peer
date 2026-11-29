//go:build !windows

package netw

import "os/exec"

func hideWindow(*exec.Cmd) {}
