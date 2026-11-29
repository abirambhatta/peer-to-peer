// Package specs checks whether this PC can host a game.
package specs

import (
	"fmt"
	"os"
	"path/filepath"

	"github.com/shirou/gopsutil/v4/cpu"
	"github.com/shirou/gopsutil/v4/disk"
	"github.com/shirou/gopsutil/v4/mem"

	"hostswap/internal/profile"
)

const (
	OK   = "ok"
	Warn = "warn"
	Fail = "fail"
)

type Check struct {
	Name  string `json:"name"`
	Have  string `json:"have"`
	Need  string `json:"need"`
	Level string `json:"level"`
	Note  string `json:"note,omitempty"`
}

const gb = 1024 * 1024 * 1024

// Run checks RAM, CPU and disk against the profile. uploadMbps is the last
// measured upload speed (0 = unknown).
func Run(req profile.Requirements, savePath string, uploadMbps float64) []Check {
	var out []Check
	if vm, err := mem.VirtualMemory(); err == nil {
		total := float64(vm.Total) / gb
		avail := float64(vm.Available) / gb
		c := Check{Name: "RAM", Have: fmt.Sprintf("%.1f GB total, %.1f GB free", total, avail), Level: OK}
		if req.MinRAMGB > 0 {
			c.Need = fmt.Sprintf("%.0f GB min", req.MinRAMGB)
			if req.RecRAMGB > 0 {
				c.Need += fmt.Sprintf(", %.0f GB recommended", req.RecRAMGB)
			}
			switch {
			case total+0.5 < req.MinRAMGB: // small tolerance: "16 GB" PCs report ~15.8
				c.Level, c.Note = Fail, "This PC has less RAM than the game's minimum."
			case req.RecRAMGB > 0 && total+0.5 < req.RecRAMGB:
				c.Level, c.Note = Warn, "Below recommended; may lag with more players."
			case avail < req.MinRAMGB:
				c.Level, c.Note = Warn, "Close other programs to free up memory."
			}
		}
		out = append(out, c)
	}
	if n, err := cpu.Counts(true); err == nil {
		c := Check{Name: "CPU threads", Have: fmt.Sprint(n), Level: OK}
		if req.MinCPUCores > 0 {
			c.Need = fmt.Sprintf("%d+", req.MinCPUCores)
			if n < req.MinCPUCores {
				c.Level, c.Note = Warn, "Fewer CPU threads than recommended."
			}
		}
		out = append(out, c)
	}
	if p := existingParent(savePath); p != "" {
		if u, err := disk.Usage(p); err == nil {
			free := float64(u.Free) / gb
			c := Check{Name: "Free disk", Have: fmt.Sprintf("%.1f GB", free), Level: OK}
			if req.MinFreeDiskGB > 0 {
				c.Need = fmt.Sprintf("%.0f GB", req.MinFreeDiskGB)
				if free < req.MinFreeDiskGB {
					c.Level, c.Note = Fail, "Not enough free space for the world and backups."
				}
			}
			out = append(out, c)
		}
	}
	up := Check{Name: "Upload speed", Level: OK, Need: "affects lag for friends and save upload time"}
	if uploadMbps > 0 {
		up.Have = fmt.Sprintf("%.1f Mbps (last measured)", uploadMbps)
		if uploadMbps < 5 {
			up.Level, up.Note = Warn, "Slow upload: friends may lag and saving after a session takes longer."
		}
	} else {
		up.Have = "not measured yet (measured on your first upload)"
	}
	out = append(out, up)
	return out
}

// Worst returns the most severe level.
func Worst(cs []Check) string {
	w := OK
	for _, c := range cs {
		if c.Level == Fail {
			return Fail
		}
		if c.Level == Warn {
			w = Warn
		}
	}
	return w
}

func existingParent(p string) string {
	for p != "" {
		if _, err := os.Stat(p); err == nil {
			return p
		}
		parent := filepath.Dir(p)
		if parent == p {
			return ""
		}
		p = parent
	}
	return ""
}
