// Package app is HostSwap's brain: it owns the config, the game profiles and
// the hosting session, and is driven by the web UI.
package app

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"os/exec"
	"regexp"
	"sort"
	"strings"
	"sync"
	"time"

	"hostswap/internal/lock"
	"hostswap/internal/proc"
	"hostswap/internal/profile"
	"hostswap/internal/saves"
	"hostswap/internal/specs"
	"hostswap/internal/store"
)

// Timings are fields so tests can shrink them.
type Timings struct {
	Heartbeat     time.Duration
	StaleAfter    time.Duration
	AppearTimeout time.Duration
	Poll          time.Duration
	Quiet         time.Duration
	QuietTimeout  time.Duration
	SnapshotQuiet time.Duration
}

func DefaultTimings() Timings {
	return Timings{
		Heartbeat:     30 * time.Second,
		StaleAfter:    3 * time.Minute,
		AppearTimeout: 10 * time.Minute,
		Poll:          3 * time.Second,
		Quiet:         10 * time.Second,
		QuietTimeout:  3 * time.Minute,
		SnapshotQuiet: 10 * time.Second,
	}
}

type App struct {
	dir string
	T   Timings
	now func() time.Time

	mu      sync.Mutex
	cfg     Config
	st      store.Store
	sess    *Session
	pending *Pending

	profMu    sync.Mutex
	profCache []profile.Profile
	profAt    time.Time
}

func New(dir string) (*App, error) {
	if err := os.MkdirAll(dir, 0o700); err != nil {
		return nil, err
	}
	cfg, err := loadConfig(dir)
	if err != nil {
		return nil, err
	}
	a := &App{dir: dir, T: DefaultTimings(), now: time.Now, cfg: cfg}
	if cfg.Storage.Configured() {
		if a.st, err = cfg.Storage.Open(); err != nil {
			return nil, err
		}
	}
	a.pending, _ = loadPending(dir)
	return a, nil
}

func (a *App) Dir() string { return a.dir }

func (a *App) Config() Config {
	a.mu.Lock()
	defer a.mu.Unlock()
	return a.cfg
}

func (a *App) store() (store.Store, error) {
	a.mu.Lock()
	defer a.mu.Unlock()
	if a.st == nil {
		return nil, errors.New("storage is not set up yet (open Settings)")
	}
	return a.st, nil
}

var nameRe = regexp.MustCompile(`^[\p{L}\p{N} _.-]{1,24}$`)

// UpdateConfig replaces the shared parts of the config (name, storage, relay, UPnP).
func (a *App) UpdateConfig(c Config) error {
	c.PlayerName = strings.TrimSpace(c.PlayerName)
	if !nameRe.MatchString(c.PlayerName) {
		return errors.New("player name must be 1-24 letters, numbers, spaces, dots, dashes or underscores")
	}
	a.mu.Lock()
	defer a.mu.Unlock()
	if a.sess != nil && a.sess.Active() {
		return errors.New("finish hosting before changing settings")
	}
	var st store.Store
	if c.Storage.Configured() {
		var err error
		if st, err = c.Storage.Open(); err != nil {
			return err
		}
	}
	a.cfg.PlayerName = c.PlayerName
	a.cfg.Storage = c.Storage
	a.cfg.Relay = c.Relay
	a.cfg.DisableUPnP = c.DisableUPnP
	a.st = st
	a.profAt = time.Time{}
	return saveConfig(a.dir, a.cfg)
}

func (a *App) ImportInvite(code string) error {
	inv, err := decodeInvite(code)
	if err != nil {
		return err
	}
	c := a.Config()
	c.Storage = inv.Storage
	frpc := c.Relay.FrpcPath
	c.Relay = inv.Relay
	c.Relay.FrpcPath = frpc
	if c.PlayerName == "" {
		c.PlayerName = "Player"
	}
	return a.UpdateConfig(c)
}

func (a *App) ExportInvite() (string, error) { return encodeInvite(a.Config()) }

// TestStorage checks that storage works, including the conditional writes the lock relies on.
func (a *App) TestStorage(ctx context.Context) error {
	st, err := a.store()
	if err != nil {
		return err
	}
	key := fmt.Sprintf("diagnostics/test-%d.json", a.now().UnixNano())
	defer st.Delete(context.Background(), key)
	tag, err := st.Put(ctx, key, []byte(`{"n":1}`), store.Cond{IfNoneMatch: true})
	if err != nil {
		return fmt.Errorf("write failed: %w", err)
	}
	if _, err := st.Put(ctx, key, []byte(`{"n":2}`), store.Cond{IfNoneMatch: true}); !errors.Is(err, store.ErrPrecondition) {
		return fmt.Errorf("storage does not support create-only writes, so the host lock would be unsafe (got %v)", err)
	}
	if _, err := st.Put(ctx, key, []byte(`{"n":3}`), store.Cond{IfMatch: `"not-the-etag"`}); !errors.Is(err, store.ErrPrecondition) {
		return fmt.Errorf("storage does not support compare-and-swap writes, so the host lock would be unsafe (got %v)", err)
	}
	if _, err := st.Put(ctx, key, []byte(`{"n":4}`), store.Cond{IfMatch: tag}); err != nil {
		return fmt.Errorf("compare-and-swap write failed: %w", err)
	}
	obj, err := st.Get(ctx, key)
	if err != nil || string(obj.Data) != `{"n":4}` {
		return fmt.Errorf("read back failed: %v", err)
	}
	return nil
}

// ---- profiles ----

func gameKey(id, rest string) string { return "games/" + id + "/" + rest }

// Profiles returns built-in profiles merged with the group's shared ones
// (a shared profile with the same ID replaces the built-in).
func (a *App) Profiles(ctx context.Context) ([]profile.Profile, error) {
	a.profMu.Lock()
	defer a.profMu.Unlock()
	if a.profCache != nil && a.now().Sub(a.profAt) < 30*time.Second {
		return a.profCache, nil
	}
	b, err := profile.Builtins()
	if err != nil {
		return nil, err
	}
	byID := map[string]profile.Profile{}
	for _, p := range b {
		byID[p.ID] = p
	}
	if st, err := a.store(); err == nil {
		keys, err := st.List(ctx, "profiles/")
		if err != nil {
			return nil, fmt.Errorf("could not load shared games: %w", err)
		}
		for _, k := range keys {
			if !strings.HasSuffix(k, ".json") {
				continue
			}
			obj, err := st.Get(ctx, k)
			if err != nil {
				continue
			}
			var p profile.Profile
			if json.Unmarshal(obj.Data, &p) != nil || p.Validate() != nil {
				continue
			}
			p.Source = "shared"
			byID[p.ID] = p
		}
	}
	out := make([]profile.Profile, 0, len(byID))
	for _, p := range byID {
		out = append(out, p)
	}
	sort.Slice(out, func(i, j int) bool { return strings.ToLower(out[i].Name) < strings.ToLower(out[j].Name) })
	a.profCache, a.profAt = out, a.now()
	return out, nil
}

func (a *App) Profile(ctx context.Context, id string) (profile.Profile, error) {
	ps, err := a.Profiles(ctx)
	if err != nil {
		return profile.Profile{}, err
	}
	for _, p := range ps {
		if p.ID == id {
			return p, nil
		}
	}
	return profile.Profile{}, fmt.Errorf("unknown game %q", id)
}

// SaveProfile shares a custom (or corrected) game profile with the whole group.
func (a *App) SaveProfile(ctx context.Context, p profile.Profile) error {
	st, err := a.store()
	if err != nil {
		return err
	}
	p.Source = ""
	if err := p.Validate(); err != nil {
		return err
	}
	b, _ := json.MarshalIndent(p, "", "  ")
	if _, err := st.Put(ctx, "profiles/"+p.ID+".json", b, store.Cond{}); err != nil {
		return err
	}
	a.profMu.Lock()
	a.profAt = time.Time{}
	a.profMu.Unlock()
	return nil
}

func (a *App) DeleteProfile(ctx context.Context, id string) error {
	st, err := a.store()
	if err != nil {
		return err
	}
	if err := st.Delete(ctx, "profiles/"+id+".json"); err != nil {
		return err
	}
	a.profMu.Lock()
	a.profAt = time.Time{}
	a.profMu.Unlock()
	return nil
}

func (a *App) SetGameSettings(id string, vals map[string]string) error {
	a.mu.Lock()
	defer a.mu.Unlock()
	clean := map[string]string{}
	for k, v := range vals {
		clean[k] = strings.TrimSpace(v)
	}
	a.cfg.Games[id] = clean
	return saveConfig(a.dir, a.cfg)
}

func (a *App) gameSettings(id string) map[string]string {
	a.mu.Lock()
	defer a.mu.Unlock()
	out := map[string]string{}
	for k, v := range a.cfg.Games[id] {
		out[k] = v
	}
	return out
}

// ---- status ----

// Latest points at the newest world version in storage.
type Latest struct {
	Key string `json:"key"`
	saves.Info
	UploadedBy string    `json:"uploaded_by"`
	UploadedAt time.Time `json:"uploaded_at"`
	Kind       string    `json:"kind"` // initial | snapshot | final | rollback
	SessionID  string    `json:"session_id"`
}

func readLatest(ctx context.Context, st store.Store, id string) (*Latest, error) {
	obj, err := st.Get(ctx, gameKey(id, "latest.json"))
	if errors.Is(err, store.ErrNotFound) {
		return nil, nil
	}
	if err != nil {
		return nil, err
	}
	var l Latest
	if err := json.Unmarshal(obj.Data, &l); err != nil {
		return nil, fmt.Errorf("latest.json is corrupt: %w", err)
	}
	return &l, nil
}

type GameView struct {
	profile.Profile
	Missing     []profile.Setting `json:"missing"`
	Local       map[string]string `json:"local"`
	Lock        *lock.Lock        `json:"lock,omitempty"`
	Stale       bool              `json:"stale"`
	HeartbeatS  int               `json:"heartbeat_age_s"`
	Latest      *Latest           `json:"latest,omitempty"`
	StatusError string            `json:"status_error,omitempty"`
}

func (a *App) Games(ctx context.Context) ([]GameView, error) {
	ps, err := a.Profiles(ctx)
	if err != nil {
		return nil, err
	}
	st, _ := a.store()
	out := make([]GameView, len(ps))
	var wg sync.WaitGroup
	for i, p := range ps {
		local := a.gameSettings(p.ID)
		out[i] = GameView{Profile: p, Missing: p.MissingSettings(local), Local: local}
		if st == nil {
			continue
		}
		wg.Add(1)
		go func(g *GameView) {
			defer wg.Done()
			l, _, err := lock.Read(ctx, st, gameKey(g.ID, "lock.json"))
			if err != nil {
				g.StatusError = err.Error()
				return
			}
			g.Lock = &l
			if l.State == lock.StateHosting {
				g.HeartbeatS = int(a.now().Sub(l.Heartbeat).Seconds())
				g.Stale = l.Stale(a.now(), a.T.StaleAfter)
			}
			if g.Latest, err = readLatest(ctx, st, g.ID); err != nil {
				g.StatusError = err.Error()
			}
		}(&out[i])
	}
	wg.Wait()
	return out, nil
}

type Preflight struct {
	Checks       []specs.Check     `json:"checks"`
	Worst        string            `json:"worst"`
	Missing      []profile.Setting `json:"missing"`
	ResolveError string            `json:"resolve_error,omitempty"`
	Running      []string          `json:"running,omitempty"`
	LocalState   string            `json:"local_state"` // none | in_sync | behind | unsynced_changes | only_local
	Warnings     []string          `json:"warnings"`
	Lock         *lock.Lock        `json:"lock,omitempty"`
	Stale        bool              `json:"stale"`
}

func (a *App) Preflight(ctx context.Context, id string) (*Preflight, error) {
	p, err := a.Profile(ctx, id)
	if err != nil {
		return nil, err
	}
	local := a.gameSettings(id)
	pf := &Preflight{Missing: p.MissingSettings(local)}
	r, err := p.Resolve(local)
	if err != nil {
		pf.ResolveError = err.Error()
		return pf, nil
	}
	pf.Checks = specs.Run(p.Requirements, r.SaveRoot, a.Config().UploadMbps)
	pf.Worst = specs.Worst(pf.Checks)
	pf.Running = proc.Running(p.Launch.WaitProcess)
	if !strings.Contains(r.Exe, "://") {
		if _, err := exec.LookPath(r.Exe); err != nil {
			pf.Warnings = append(pf.Warnings, "Program not found: "+r.Exe)
		}
	}
	st, err := a.store()
	if err != nil {
		return nil, err
	}
	l, _, err := lock.Read(ctx, st, gameKey(id, "lock.json"))
	if err != nil {
		return nil, err
	}
	pf.Lock = &l
	pf.Stale = l.Stale(a.now(), a.T.StaleAfter)
	latest, err := readLatest(ctx, st, id)
	if err != nil {
		return nil, err
	}
	localHash, err := saves.TreeHash(r.SaveRoot, r.SaveInclude, r.Save.Exclude)
	if err != nil {
		pf.Warnings = append(pf.Warnings, "Could not read local save: "+err.Error())
	}
	last := a.Config().LastSynced[id]
	switch {
	case latest == nil && localHash == "":
		pf.LocalState = "none"
	case latest == nil:
		pf.LocalState = "only_local"
	case localHash == latest.TreeHash:
		pf.LocalState = "in_sync"
	case localHash != "" && localHash != last:
		pf.LocalState = "unsynced_changes"
		pf.Warnings = append(pf.Warnings, "This PC's copy of the world has changes that were never uploaded (played outside HostSwap?). It will be moved to a backup folder, not deleted, before the shared world is downloaded.")
	default:
		pf.LocalState = "behind"
	}
	if len(pf.Running) > 0 {
		pf.Warnings = append(pf.Warnings, "Close "+strings.Join(pf.Running, ", ")+" first so the world can be swapped safely.")
	}
	return pf, nil
}

// VersionMeta is stored next to each version zip.
type VersionMeta = Latest

func (a *App) Versions(ctx context.Context, id string) ([]VersionMeta, error) {
	st, err := a.store()
	if err != nil {
		return nil, err
	}
	keys, err := st.List(ctx, gameKey(id, "versions/"))
	if err != nil {
		return nil, err
	}
	out := []VersionMeta{}
	for _, k := range keys {
		if !strings.HasSuffix(k, ".json") {
			continue
		}
		obj, err := st.Get(ctx, k)
		if err != nil {
			continue
		}
		var m VersionMeta
		if json.Unmarshal(obj.Data, &m) == nil {
			out = append(out, m)
		}
	}
	sort.Slice(out, func(i, j int) bool { return out[i].UploadedAt.After(out[j].UploadedAt) })
	return out, nil
}

// Rollback makes an older version the latest. Only allowed while nobody hosts.
func (a *App) Rollback(ctx context.Context, id, key string) error {
	st, err := a.store()
	if err != nil {
		return err
	}
	vs, err := a.Versions(ctx, id)
	if err != nil {
		return err
	}
	var target *VersionMeta
	for i := range vs {
		if vs[i].Key == key {
			target = &vs[i]
		}
	}
	if target == nil {
		return errors.New("version not found")
	}
	me := a.Config().PlayerName
	sid := newID()
	l, tag, err := lock.Acquire(ctx, st, gameKey(id, "lock.json"), me, sid, a.T.StaleAfter, false, a.now)
	if err != nil {
		return err
	}
	rb := *target
	rb.Kind, rb.UploadedBy, rb.UploadedAt, rb.SessionID = "rollback", me, a.now(), sid
	b, _ := json.MarshalIndent(rb, "", "  ")
	_, perr := st.Put(ctx, gameKey(id, "latest.json"), b, store.Cond{})
	if err := lock.Release(ctx, st, gameKey(id, "lock.json"), tag, l, a.now()); err != nil && perr == nil {
		return err
	}
	return perr
}
