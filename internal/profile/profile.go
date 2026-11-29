// Package profile describes how to host one game. All game knowledge lives in
// profiles, so supporting a new game means writing a profile, not code.
package profile

import (
	"embed"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"regexp"
	"sort"
	"strings"
)

const (
	ModeDedicated = "dedicated_server" // HostSwap starts a server program; friends join by address
	ModeInGame    = "in_game"          // host starts the game and hosts from its menu; friends join via Steam/Epic invites
)

type Setting struct {
	Key     string `json:"key"`
	Label   string `json:"label"`
	Kind    string `json:"kind"` // dir | file | text
	Default string `json:"default,omitempty"`
	Help    string `json:"help,omitempty"`
}

type SaveSpec struct {
	Root    string   `json:"root"`    // folder the save lives in (may use {variables})
	Include []string `json:"include"` // files/folders under Root to sync; missing ones are skipped
	Exclude []string `json:"exclude,omitempty"`
}

type LaunchSpec struct {
	Exe  string   `json:"exe"` // program path, or a URL such as steam://rungameid/892970
	Args []string `json:"args,omitempty"`
	Cwd  string   `json:"cwd,omitempty"`
	// WaitProcess lists process names to wait for. Hosting ends when none of them
	// is running. Needed when Exe is a launcher or URL that exits immediately.
	WaitProcess []string `json:"wait_process,omitempty"`
	// StopStdin: lines written to the server's console for a clean stop.
	StopStdin []string `json:"stop_stdin,omitempty"`
	// SnapshotBefore/After: console lines sent around mid-session backups
	// (e.g. Minecraft "save-off"/"save-all flush" then "save-on").
	SnapshotBefore []string `json:"snapshot_before,omitempty"`
	SnapshotAfter  []string `json:"snapshot_after,omitempty"`
}

type Port struct {
	Port  int    `json:"port"`
	Proto string `json:"proto"` // tcp | udp
	Label string `json:"label,omitempty"`
}

type Requirements struct {
	MinRAMGB      float64 `json:"min_ram_gb,omitempty"`
	RecRAMGB      float64 `json:"rec_ram_gb,omitempty"`
	MinCPUCores   int     `json:"min_cpu_cores,omitempty"`
	MinFreeDiskGB float64 `json:"min_free_disk_gb,omitempty"`
}

type Profile struct {
	ID              string       `json:"id"`
	Name            string       `json:"name"`
	Mode            string       `json:"mode"`
	Notes           string       `json:"notes,omitempty"`
	Settings        []Setting    `json:"settings,omitempty"`
	Save            SaveSpec     `json:"save"`
	Launch          LaunchSpec   `json:"launch"`
	Ports           []Port       `json:"ports,omitempty"`
	Requirements    Requirements `json:"requirements,omitempty"`
	KeepVersions    int          `json:"keep_versions,omitempty"`
	SnapshotMinutes int          `json:"snapshot_minutes,omitempty"`
	Source          string       `json:"source,omitempty"` // builtin | shared (set at load time)
}

var idRe = regexp.MustCompile(`^[a-z0-9][a-z0-9-]{1,40}$`)

func (p *Profile) Validate() error {
	var errs []string
	if !idRe.MatchString(p.ID) {
		errs = append(errs, "id must be 2-41 lowercase letters, digits or dashes")
	}
	if strings.TrimSpace(p.Name) == "" {
		errs = append(errs, "name is required")
	}
	if p.Mode != ModeDedicated && p.Mode != ModeInGame {
		errs = append(errs, "mode must be dedicated_server or in_game")
	}
	if p.Save.Root == "" || len(p.Save.Include) == 0 {
		errs = append(errs, "save root and at least one save file/folder are required")
	}
	for _, inc := range p.Save.Include {
		if strings.Contains(inc, "..") || filepath.IsAbs(inc) {
			errs = append(errs, fmt.Sprintf("save entry %q must be relative to the save root", inc))
		}
	}
	if p.Launch.Exe == "" {
		errs = append(errs, "launch program is required")
	}
	if p.Mode == ModeDedicated && len(p.Ports) == 0 {
		errs = append(errs, "dedicated servers need at least one port")
	}
	for _, pt := range p.Ports {
		if pt.Port < 1 || pt.Port > 65535 || (pt.Proto != "tcp" && pt.Proto != "udp") {
			errs = append(errs, fmt.Sprintf("bad port %d/%s", pt.Port, pt.Proto))
		}
	}
	if len(errs) > 0 {
		return fmt.Errorf("profile %q: %s", p.ID, strings.Join(errs, "; "))
	}
	if p.KeepVersions <= 0 {
		p.KeepVersions = 10
	}
	return nil
}

//go:embed builtin/*.json
var builtinFS embed.FS

func Builtins() ([]Profile, error) {
	entries, err := builtinFS.ReadDir("builtin")
	if err != nil {
		return nil, err
	}
	var out []Profile
	for _, e := range entries {
		b, err := builtinFS.ReadFile("builtin/" + e.Name())
		if err != nil {
			return nil, err
		}
		var p Profile
		if err := json.Unmarshal(b, &p); err != nil {
			return nil, fmt.Errorf("%s: %w", e.Name(), err)
		}
		if err := p.Validate(); err != nil {
			return nil, err
		}
		p.Source = "builtin"
		out = append(out, p)
	}
	sort.Slice(out, func(i, j int) bool { return out[i].Name < out[j].Name })
	return out, nil
}

var varRe = regexp.MustCompile(`\{([A-Za-z_][A-Za-z0-9_]*)\}`)

// Vars builds the variable table: machine-local settings (with profile defaults)
// plus common folders such as {USERPROFILE}, {APPDATA}, {LOCALAPPDATA}, {HOME}.
func (p *Profile) Vars(local map[string]string) map[string]string {
	v := map[string]string{}
	home, _ := os.UserHomeDir()
	v["HOME"] = home
	v["USERPROFILE"] = firstNonEmpty(os.Getenv("USERPROFILE"), home)
	v["APPDATA"] = firstNonEmpty(os.Getenv("APPDATA"), filepath.Join(home, ".config"))
	v["LOCALAPPDATA"] = firstNonEmpty(os.Getenv("LOCALAPPDATA"), filepath.Join(home, ".local", "share"))
	for _, s := range p.Settings {
		if val := strings.TrimSpace(local[s.Key]); val != "" {
			v[s.Key] = val
		} else if s.Default != "" {
			v[s.Key] = s.Default
		}
	}
	return v
}

// MissingSettings lists settings this PC still has to fill in.
func (p *Profile) MissingSettings(local map[string]string) []Setting {
	var out []Setting
	vars := p.Vars(local)
	for _, s := range p.Settings {
		if vars[s.Key] == "" {
			out = append(out, s)
		}
	}
	return out
}

func firstNonEmpty(a ...string) string {
	for _, s := range a {
		if s != "" {
			return s
		}
	}
	return ""
}

// Expand replaces {var} references. Unknown variables are an error, never a guess.
func Expand(s string, vars map[string]string) (string, error) {
	var missing []string
	out := varRe.ReplaceAllStringFunc(s, func(m string) string {
		k := m[1 : len(m)-1]
		if val, ok := vars[k]; ok && val != "" {
			return val
		}
		missing = append(missing, k)
		return m
	})
	if len(missing) > 0 {
		return "", fmt.Errorf("not set on this PC: %s", strings.Join(missing, ", "))
	}
	return out, nil
}

// Resolved is a profile with every {variable} filled in for this PC.
type Resolved struct {
	Profile
	SaveRoot    string
	SaveInclude []string
	Exe         string
	Args        []string
	Cwd         string
}

func (p *Profile) Resolve(local map[string]string) (*Resolved, error) {
	vars := p.Vars(local)
	r := &Resolved{Profile: *p}
	var err error
	if r.SaveRoot, err = Expand(p.Save.Root, vars); err != nil {
		return nil, err
	}
	r.SaveRoot = filepath.Clean(filepath.FromSlash(r.SaveRoot))
	for _, inc := range p.Save.Include {
		e, err := Expand(inc, vars)
		if err != nil {
			return nil, err
		}
		r.SaveInclude = append(r.SaveInclude, filepath.ToSlash(e))
	}
	if r.Exe, err = Expand(p.Launch.Exe, vars); err != nil {
		return nil, err
	}
	if !strings.Contains(r.Exe, "://") {
		r.Exe = filepath.FromSlash(r.Exe)
	}
	for _, a := range p.Launch.Args {
		e, err := Expand(a, vars)
		if err != nil {
			return nil, err
		}
		r.Args = append(r.Args, e)
	}
	if p.Launch.Cwd != "" {
		if r.Cwd, err = Expand(p.Launch.Cwd, vars); err != nil {
			return nil, err
		}
		r.Cwd = filepath.FromSlash(r.Cwd)
	}
	return r, nil
}
