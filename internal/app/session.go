package app

import (
	"context"
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"sort"
	"strings"
	"sync"
	"time"

	"hostswap/internal/lock"
	"hostswap/internal/netw"
	"hostswap/internal/proc"
	"hostswap/internal/profile"
	"hostswap/internal/saves"
	"hostswap/internal/specs"
	"hostswap/internal/store"
)

const (
	PhaseStarting     = "starting"
	PhaseDownloading  = "downloading"
	PhaseNetwork      = "network"
	PhaseLaunching    = "launching"
	PhaseRunning      = "running"
	PhaseSaving       = "saving"
	PhaseUploading    = "uploading"
	PhaseUploadFailed = "upload_failed"
	PhaseReleasing    = "releasing"
	PhaseDone         = "done"
	PhaseError        = "error"
)

type LogLine struct {
	At    time.Time `json:"at"`
	Level string    `json:"level"` // info | warn | error
	Msg   string    `json:"msg"`
}

type Session struct {
	ID        string
	GameID    string
	GameName  string
	Mode      string
	StartedAt time.Time

	app *App
	st  store.Store
	r   *profile.Resolved
	me  string

	mu        sync.Mutex
	phase     string
	errMsg    string
	log       []LogLine
	addresses []lock.Address
	lost      bool
	runner    *proc.Runner
	upnp      *netw.UPnPMapping
	relay     *netw.Relay
	retry     chan string // "retry" | "release"
	stopHB    chan struct{}

	lockMu sync.Mutex
	lk     lock.Lock
	etag   string
}

type SessionView struct {
	ID        string         `json:"id"`
	GameID    string         `json:"game_id"`
	GameName  string         `json:"game_name"`
	Mode      string         `json:"mode"`
	Phase     string         `json:"phase"`
	Error     string         `json:"error,omitempty"`
	Active    bool           `json:"active"`
	Lost      bool           `json:"lost"`
	StartedAt time.Time      `json:"started_at"`
	Addresses []lock.Address `json:"addresses"`
	Log       []LogLine      `json:"log"`
	Console   []string       `json:"console"`
	CanSend   bool           `json:"can_send"`
	CanStop   bool           `json:"can_stop"`
	CanKill   bool           `json:"can_kill"`
}

func newID() string {
	b := make([]byte, 8)
	_, _ = rand.Read(b)
	return hex.EncodeToString(b)
}

func (s *Session) Active() bool {
	s.mu.Lock()
	defer s.mu.Unlock()
	return s.phase != PhaseDone && s.phase != PhaseError
}

func (s *Session) View() SessionView {
	s.mu.Lock()
	defer s.mu.Unlock()
	v := SessionView{
		ID: s.ID, GameID: s.GameID, GameName: s.GameName, Mode: s.Mode, Phase: s.phase, Error: s.errMsg,
		Active: s.phase != PhaseDone && s.phase != PhaseError, Lost: s.lost, StartedAt: s.StartedAt,
		Addresses: append([]lock.Address(nil), s.addresses...), Log: append([]LogLine(nil), s.log...),
	}
	if s.runner != nil {
		v.Console = s.runner.Output()
		v.CanSend = s.runner.CanSend()
		v.CanStop = s.runner.CanSend() && len(s.r.Launch.StopStdin) > 0
		v.CanKill = s.phase == PhaseRunning || s.phase == PhaseLaunching
	}
	return v
}

func (s *Session) logf(level, format string, args ...any) {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.log = append(s.log, LogLine{At: time.Now(), Level: level, Msg: fmt.Sprintf(format, args...)})
	if len(s.log) > 400 {
		s.log = s.log[len(s.log)-400:]
	}
}

func (s *Session) setPhase(p string) {
	s.mu.Lock()
	s.phase = p
	s.mu.Unlock()
}

func (s *Session) Phase() string {
	s.mu.Lock()
	defer s.mu.Unlock()
	return s.phase
}

// updateLock pushes heartbeat/phase/addresses. Returns lock.ErrLost if someone took over.
func (s *Session) updateLock(ctx context.Context) error {
	s.lockMu.Lock()
	defer s.lockMu.Unlock()
	s.mu.Lock()
	if s.lost {
		s.mu.Unlock()
		return lock.ErrLost
	}
	l := s.lk
	l.Heartbeat = s.app.now()
	l.Phase = s.phase
	l.Addresses = append([]lock.Address(nil), s.addresses...)
	s.mu.Unlock()
	tag, err := lock.Update(ctx, s.st, gameKey(s.GameID, "lock.json"), s.etag, l)
	if errors.Is(err, lock.ErrLost) {
		s.mu.Lock()
		s.lost = true
		s.mu.Unlock()
		s.logf("error", "Someone else took over hosting (our heartbeat stopped for too long). This session's progress will be saved as a conflict copy, not as the latest world.")
		return err
	}
	if err != nil {
		return err
	}
	s.lk, s.etag = l, tag
	return nil
}

func (s *Session) heartbeatLoop() {
	t := time.NewTicker(s.app.T.Heartbeat)
	defer t.Stop()
	renew := time.NewTicker(30 * time.Minute)
	defer renew.Stop()
	for {
		select {
		case <-s.stopHB:
			return
		case <-renew.C:
			s.mu.Lock()
			m := s.upnp
			s.mu.Unlock()
			if err := m.Renew(context.Background()); err != nil {
				s.logf("warn", "Could not renew router port forward: %v", err)
			}
		case <-t.C:
			ctx, cancel := context.WithTimeout(context.Background(), 20*time.Second)
			err := s.updateLock(ctx)
			cancel()
			if errors.Is(err, lock.ErrLost) {
				return
			}
			if err != nil {
				s.logf("warn", "Heartbeat failed (internet problem?): %v", err)
			}
		}
	}
}

// HostOptions are the user's confirmations from the preflight screen.
type HostOptions struct {
	Takeover    bool `json:"takeover"`     // take over a stale lock
	IgnoreSpecs bool `json:"ignore_specs"` // host despite failed spec checks
}

// Host acquires the lock and starts the hosting session in the background.
func (a *App) Host(ctx context.Context, id string, opt HostOptions) (*Session, error) {
	a.mu.Lock()
	if a.sess != nil && a.sess.Active() {
		a.mu.Unlock()
		return nil, fmt.Errorf("already hosting %s", a.sess.GameName)
	}
	if a.pending != nil {
		a.mu.Unlock()
		return nil, errors.New("an earlier session did not finish uploading; resolve it first")
	}
	me := a.cfg.PlayerName
	st := a.st
	a.mu.Unlock()
	if st == nil {
		return nil, errors.New("storage is not set up yet (open Settings)")
	}
	if me == "" {
		return nil, errors.New("set your player name in Settings first")
	}
	p, err := a.Profile(ctx, id)
	if err != nil {
		return nil, err
	}
	r, err := p.Resolve(a.gameSettings(id))
	if err != nil {
		return nil, fmt.Errorf("finish this game's setup on this PC: %w", err)
	}
	if running := proc.Running(p.Launch.WaitProcess); len(running) > 0 {
		return nil, fmt.Errorf("close %s first so the world can be swapped safely", strings.Join(running, ", "))
	}
	if !opt.IgnoreSpecs {
		if specs.Worst(specs.Run(p.Requirements, r.SaveRoot, a.Config().UploadMbps)) == specs.Fail {
			return nil, errors.New("this PC failed the spec check")
		}
	}
	if !strings.Contains(r.Exe, "://") {
		if _, err := exec.LookPath(r.Exe); err != nil {
			return nil, fmt.Errorf("program not found: %s", r.Exe)
		}
	}
	s := &Session{
		ID: newID(), GameID: id, GameName: p.Name, Mode: p.Mode, StartedAt: a.now(),
		app: a, st: st, r: r, me: me, phase: PhaseStarting,
		retry: make(chan string, 1), stopHB: make(chan struct{}),
	}
	l, tag, err := lock.Acquire(ctx, st, gameKey(id, "lock.json"), me, s.ID, a.T.StaleAfter, opt.Takeover, a.now)
	if err != nil {
		return nil, err
	}
	s.lk, s.etag = l, tag
	if opt.Takeover && l.LastHost != "" && l.LastHost != me {
		s.logf("warn", "Took over from %s, whose session stopped responding. Anything they did after their last upload is still on their PC; HostSwap will save it as a conflict copy when they next open it.", l.LastHost)
	}
	pend := &Pending{GameID: id, SessionID: s.ID, StartedAt: s.StartedAt}
	if err := savePending(a.dir, pend); err != nil {
		_ = lock.Release(ctx, st, gameKey(id, "lock.json"), tag, l, a.now())
		return nil, err
	}
	a.mu.Lock()
	a.sess, a.pending = s, nil
	a.mu.Unlock()
	s.logf("info", "You are the host of %s.", p.Name)
	go s.heartbeatLoop()
	go s.run()
	return s, nil
}

func (a *App) Session() *Session {
	a.mu.Lock()
	defer a.mu.Unlock()
	return a.sess
}

func (s *Session) fail(err error) {
	s.logf("error", "%v", err)
	s.mu.Lock()
	s.errMsg = err.Error()
	s.mu.Unlock()
}

// run is the whole hosting session after the lock is ours.
func (s *Session) run() {
	ctx := context.Background()
	defer func() {
		if r := recover(); r != nil {
			s.fail(fmt.Errorf("internal error: %v", r))
			s.finish(ctx, false)
		}
	}()
	if err := s.download(ctx); err != nil {
		s.fail(fmt.Errorf("could not get the latest world: %w", err))
		s.finish(ctx, true) // nothing was played, so it is safe to release
		return
	}
	s.setupNetwork(ctx)
	s.setPhase(PhaseLaunching)
	_ = s.updateLock(ctx)
	logPath := filepath.Join(s.app.dir, "logs", s.GameID+"-"+time.Now().Format("20060102-150405")+".log")
	_ = os.MkdirAll(filepath.Dir(logPath), 0o700)
	runner, err := proc.Start(s.r, logPath)
	if err != nil {
		s.fail(err)
		s.finish(ctx, true)
		return
	}
	s.mu.Lock()
	s.runner = runner
	s.mu.Unlock()
	if s.Mode == profile.ModeInGame {
		s.logf("info", "Starting the game. Load the world, start hosting from the game's menu, and invite friends through Steam/your friends list.")
	} else {
		s.logf("info", "Server started. Friends can join at the address shown.")
	}
	s.setPhase(PhaseRunning)
	_ = s.updateLock(ctx)

	stopSnap := make(chan struct{})
	if s.r.SnapshotMinutes > 0 {
		go s.snapshotLoop(stopSnap)
	}
	waitErr := runner.Wait(ctx, s.app.T.AppearTimeout, s.app.T.Poll, func(p string) { s.logf("info", "%s", p) })
	close(stopSnap)
	if waitErr != nil {
		s.logf("warn", "%v", waitErr)
	}
	s.logf("info", "Game closed. Waiting for the save files to finish writing...")
	s.setPhase(PhaseSaving)
	_ = s.updateLock(ctx)
	if err := saves.WaitQuiet(s.r.SaveRoot, s.r.SaveInclude, s.r.Save.Exclude, s.app.T.Quiet, time.Second/2, s.app.T.QuietTimeout); err != nil {
		s.logf("warn", "%v; uploading anyway", err)
	}
	s.teardownNetwork()
	for {
		s.setPhase(PhaseUploading)
		err := s.upload(ctx, "final")
		if err == nil {
			break
		}
		s.fail(fmt.Errorf("upload failed: %w", err))
		s.setPhase(PhaseUploadFailed)
		s.logf("warn", "You are still the host, so nobody gets an old world. Fix the connection and press Retry upload.")
		if <-s.retry == "release" {
			s.logf("warn", "Released without uploading. Your progress stays on this PC; the next host will get the previous version.")
			break
		}
		s.mu.Lock()
		s.errMsg = ""
		s.mu.Unlock()
	}
	s.finish(ctx, true)
}

func (s *Session) finish(ctx context.Context, release bool) {
	s.teardownNetwork()
	close(s.stopHB)
	s.mu.Lock()
	lost := s.lost
	failed := s.errMsg != ""
	s.mu.Unlock()
	if release && !lost {
		s.setPhase(PhaseReleasing)
		s.lockMu.Lock()
		err := lock.Release(ctx, s.st, gameKey(s.GameID, "lock.json"), s.etag, s.lk, s.app.now())
		s.lockMu.Unlock()
		if err != nil {
			s.logf("warn", "Could not release the host lock (%v). It will expire on its own in %s.", err, s.app.T.StaleAfter)
		} else {
			s.logf("info", "Hosting finished. Anyone can host next.")
		}
	}
	if release {
		clearPending(s.app.dir)
	}
	if failed {
		s.setPhase(PhaseError)
	} else {
		s.setPhase(PhaseDone)
	}
}

func (s *Session) backupDir() string {
	return filepath.Join(s.app.dir, "local-backups", s.GameID, time.Now().Format("20060102-150405"))
}

func (s *Session) download(ctx context.Context) error {
	s.setPhase(PhaseDownloading)
	_ = s.updateLock(ctx)
	latest, err := readLatest(ctx, s.st, s.GameID)
	if err != nil {
		return err
	}
	localHash, err := saves.TreeHash(s.r.SaveRoot, s.r.SaveInclude, s.r.Save.Exclude)
	if err != nil {
		return fmt.Errorf("reading local save: %w", err)
	}
	if latest == nil {
		if localHash == "" {
			s.logf("info", "No world exists yet. The game will create a new one, and it will be uploaded when you finish.")
			return nil
		}
		s.logf("info", "No shared world yet. Uploading this PC's world as the first version...")
		return s.upload(ctx, "initial")
	}
	if localHash == latest.TreeHash {
		s.logf("info", "This PC already has the latest world (from %s, %s).", latest.UploadedBy, latest.UploadedAt.Local().Format("Jan 2 15:04"))
		s.app.setSynced(s.GameID, localHash)
		return nil
	}
	if localHash != "" && localHash != s.app.Config().LastSynced[s.GameID] {
		s.logf("warn", "This PC's copy of the world had changes that were never uploaded. They are being kept in a backup folder.")
	}
	s.logf("info", "Downloading the latest world (%s, saved by %s at %s)...", humanBytes(latest.Size), latest.UploadedBy, latest.UploadedAt.Local().Format("Jan 2 15:04"))
	tmp := filepath.Join(s.app.dir, "tmp", s.ID+"-download.zip")
	defer os.Remove(tmp)
	if err := s.st.GetToFile(ctx, latest.Key, tmp); err != nil {
		return err
	}
	sum, err := fileSHA(tmp)
	if err != nil {
		return err
	}
	if sum != latest.SHA256 {
		return errors.New("downloaded world is damaged (checksum mismatch); try again")
	}
	bdir := s.backupDir()
	n, err := saves.Restore(tmp, s.r.SaveRoot, s.r.SaveInclude, bdir)
	if err != nil {
		return err
	}
	if n > 0 {
		s.logf("info", "Your previous local copy was moved to %s", bdir)
	}
	s.app.setSynced(s.GameID, latest.TreeHash)
	s.logf("info", "World is ready.")
	return nil
}

func (s *Session) setupNetwork(ctx context.Context) {
	s.setPhase(PhaseNetwork)
	var addrs []lock.Address
	if s.Mode == profile.ModeInGame {
		addrs = append(addrs, lock.Address{Label: "Join", Value: "Through the game's friends list / invite (e.g. Steam)"})
		s.mu.Lock()
		s.addresses = addrs
		s.mu.Unlock()
		_ = s.updateLock(ctx)
		return
	}
	ports := s.r.Ports
	main := ports[0].Port
	cfg := s.app.Config()
	if lan := netw.LANAddress(); lan != "" {
		addrs = append(addrs, lock.Address{Label: "Same house (LAN)", Value: fmt.Sprintf("%s:%d", lan, main)})
	}
	reachable := false
	if !cfg.DisableUPnP {
		s.logf("info", "Asking your router to open port(s) %s...", portList(ports))
		m, err := netw.OpenPorts(ctx, ports, "HostSwap "+s.GameName)
		if err != nil {
			s.logf("warn", "Router port opening didn't work: %v", err)
		} else {
			s.mu.Lock()
			s.upnp = m
			s.mu.Unlock()
			reachable = true
			addrs = append(addrs, lock.Address{Label: "Direct (fastest)", Value: fmt.Sprintf("%s:%d", m.ExternalIP, main)})
			s.logf("info", "Router opened the ports. Direct address: %s:%d", m.ExternalIP, main)
		}
	}
	if cfg.Relay.Enabled {
		s.logf("info", "Connecting to the relay %s...", cfg.Relay.ServerAddr)
		r, err := netw.StartRelay(ctx, cfg.Relay, s.GameID, ports, filepath.Join(s.app.dir, "tmp"))
		if err != nil {
			s.logf("warn", "%v", err)
		} else {
			s.mu.Lock()
			s.relay = r
			s.mu.Unlock()
			reachable = true
			addrs = append(addrs, lock.Address{Label: "Relay (always works)", Value: fmt.Sprintf("%s:%d", cfg.Relay.Host(), main)})
			s.logf("info", "Relay is up. Relay address: %s:%d", cfg.Relay.Host(), main)
		}
	}
	if !reachable {
		s.logf("warn", "Friends outside your home network can't reach this server: the router didn't open ports and no relay is configured. Set up the relay in Settings.")
	}
	s.mu.Lock()
	s.addresses = addrs
	s.mu.Unlock()
	_ = s.updateLock(ctx)
}

func (s *Session) teardownNetwork() {
	s.mu.Lock()
	m, r := s.upnp, s.relay
	s.upnp, s.relay = nil, nil
	s.mu.Unlock()
	m.Close()
	r.Stop()
}

func (s *Session) snapshotLoop(stop chan struct{}) {
	t := time.NewTicker(time.Duration(s.r.SnapshotMinutes) * time.Minute)
	defer t.Stop()
	for {
		select {
		case <-stop:
			return
		case <-t.C:
			s.snapshot(stop)
		}
	}
}

func (s *Session) snapshot(stop chan struct{}) {
	s.mu.Lock()
	runner := s.runner
	s.mu.Unlock()
	if runner != nil && runner.CanSend() && len(s.r.Launch.SnapshotBefore) > 0 {
		for _, c := range s.r.Launch.SnapshotBefore {
			_ = runner.Send(c)
		}
		defer func() {
			for _, c := range s.r.Launch.SnapshotAfter {
				_ = runner.Send(c)
			}
		}()
		select {
		case <-stop:
			return
		case <-time.After(5 * time.Second):
		}
	}
	if err := saves.WaitQuiet(s.r.SaveRoot, s.r.SaveInclude, s.r.Save.Exclude, s.app.T.SnapshotQuiet, time.Second/2, time.Minute); err != nil {
		s.logf("warn", "Skipped the mid-session backup: the game kept writing its save.")
		return
	}
	if err := s.upload(context.Background(), "snapshot"); err != nil {
		s.logf("warn", "Mid-session backup failed: %v", err)
	}
}

var unsafeName = regexp.MustCompile(`[^A-Za-z0-9_-]+`)

// upload packs the save and makes it the latest version (or a conflict copy if we lost the lock).
func (s *Session) upload(ctx context.Context, kind string) error {
	return s.app.uploadSave(ctx, s.st, s.r, s.GameID, s.ID, s.me, kind, func() error { return s.updateLock(ctx) }, s.logf)
}

func (a *App) uploadSave(ctx context.Context, st store.Store, r *profile.Resolved, gameID, sessionID, me, kind string, stillHost func() error, logf func(string, string, ...any)) error {
	tmp := filepath.Join(a.dir, "tmp", sessionID+"-"+kind+".zip")
	defer os.Remove(tmp)
	info, err := saves.Pack(r.SaveRoot, r.SaveInclude, r.Save.Exclude, tmp)
	if errors.Is(err, saves.ErrNoSave) {
		logf("warn", "No save files found to upload (%v). Check the save folder in this game's setup.", err)
		return nil
	}
	if err != nil {
		return err
	}
	latest, err := readLatest(ctx, st, gameID)
	if err != nil {
		return err
	}
	if latest != nil && latest.TreeHash == info.TreeHash {
		if kind != "snapshot" {
			logf("info", "World unchanged since the last upload; nothing to upload.")
		}
		a.setSynced(gameID, info.TreeHash)
		return nil
	}
	stamp := a.now().UTC().Format("20060102T150405Z")
	who := unsafeName.ReplaceAllString(me, "_")
	lost := errors.Is(stillHost(), lock.ErrLost)
	if lost {
		key := gameKey(gameID, fmt.Sprintf("conflicts/%s_%s.zip", stamp, who))
		if err := st.PutFile(ctx, key, tmp); err != nil {
			return err
		}
		logf("warn", "Saved your world as a conflict copy (%s) because someone else is hosting now. A friend can roll back to it from Versions if needed.", key)
		return nil
	}
	key := gameKey(gameID, fmt.Sprintf("versions/%s_%s_%s.zip", stamp, who, kind))
	if kind != "snapshot" {
		logf("info", "Uploading the world (%s)...", humanBytes(info.Size))
	}
	t0 := time.Now()
	if err := st.PutFile(ctx, key, tmp); err != nil {
		return err
	}
	if secs := time.Since(t0).Seconds(); info.Size > 2<<20 && secs > 0 {
		a.mu.Lock()
		a.cfg.UploadMbps = float64(info.Size) * 8 / 1e6 / secs
		_ = saveConfig(a.dir, a.cfg)
		a.mu.Unlock()
	}
	meta := Latest{Key: key, Info: info, UploadedBy: me, UploadedAt: a.now(), Kind: kind, SessionID: sessionID}
	b, _ := json.MarshalIndent(meta, "", "  ")
	if _, err := st.Put(ctx, strings.TrimSuffix(key, ".zip")+".json", b, store.Cond{}); err != nil {
		return err
	}
	if errors.Is(stillHost(), lock.ErrLost) {
		logf("warn", "Lost the host lock during upload; your world was kept as version %s but not made the latest.", key)
		return nil
	}
	if _, err := st.Put(ctx, gameKey(gameID, "latest.json"), b, store.Cond{}); err != nil {
		return err
	}
	a.setSynced(gameID, info.TreeHash)
	if kind == "snapshot" {
		logf("info", "Mid-session backup uploaded (%s).", humanBytes(info.Size))
	} else {
		logf("info", "World uploaded (%s).", humanBytes(info.Size))
	}
	a.prune(ctx, st, gameID, r.KeepVersions, key, logf)
	return nil
}

// prune keeps the newest `keep` versions (and never deletes the latest).
func (a *App) prune(ctx context.Context, st store.Store, gameID string, keep int, latestKey string, logf func(string, string, ...any)) {
	keys, err := st.List(ctx, gameKey(gameID, "versions/"))
	if err != nil {
		return
	}
	var zips []string
	for _, k := range keys {
		if strings.HasSuffix(k, ".zip") {
			zips = append(zips, k)
		}
	}
	sort.Strings(zips) // names start with a UTC timestamp
	for len(zips) > keep {
		k := zips[0]
		zips = zips[1:]
		if k == latestKey {
			continue
		}
		_ = st.Delete(ctx, k)
		_ = st.Delete(ctx, strings.TrimSuffix(k, ".zip")+".json")
	}
}

func (a *App) setSynced(id, hash string) {
	a.mu.Lock()
	defer a.mu.Unlock()
	a.cfg.LastSynced[id] = hash
	_ = saveConfig(a.dir, a.cfg)
}

// ---- controls ----

func (a *App) activeSession() (*Session, error) {
	s := a.Session()
	if s == nil || !s.Active() {
		return nil, errors.New("not hosting right now")
	}
	return s, nil
}

// Stop asks the server to shut down cleanly (only for servers with a console stop command).
func (a *App) Stop() error {
	s, err := a.activeSession()
	if err != nil {
		return err
	}
	s.mu.Lock()
	runner := s.runner
	s.mu.Unlock()
	if runner == nil || !runner.CanSend() || len(s.r.Launch.StopStdin) == 0 {
		return errors.New("close the game or server window normally; HostSwap will notice and upload")
	}
	s.logf("info", "Stopping the server cleanly...")
	for _, c := range s.r.Launch.StopStdin {
		if err := runner.Send(c); err != nil {
			return err
		}
	}
	return nil
}

func (a *App) Kill() error {
	s, err := a.activeSession()
	if err != nil {
		return err
	}
	s.mu.Lock()
	runner := s.runner
	s.mu.Unlock()
	if runner == nil {
		return errors.New("nothing is running yet")
	}
	s.logf("warn", "Force-stopping. Progress since the game's last autosave may be lost.")
	return runner.Kill()
}

func (a *App) SendCommand(line string) error {
	s, err := a.activeSession()
	if err != nil {
		return err
	}
	s.mu.Lock()
	runner := s.runner
	s.mu.Unlock()
	if runner == nil {
		return errors.New("server is not running")
	}
	s.logf("info", "> %s", line)
	return runner.Send(line)
}

func (a *App) RetryUpload(release bool) error {
	s, err := a.activeSession()
	if err != nil {
		return err
	}
	if s.Phase() != PhaseUploadFailed {
		return errors.New("no failed upload to retry")
	}
	cmd := "retry"
	if release {
		cmd = "release"
	}
	select {
	case s.retry <- cmd:
	default:
	}
	return nil
}

// CanQuit reports whether closing HostSwap is safe.
func (a *App) CanQuit() error {
	if s := a.Session(); s != nil && s.Active() {
		return errors.New("you are hosting; finish the session first")
	}
	return nil
}

func portList(ps []profile.Port) string {
	var parts []string
	for _, p := range ps {
		parts = append(parts, fmt.Sprintf("%d/%s", p.Port, strings.ToUpper(p.Proto)))
	}
	return strings.Join(parts, ", ")
}

func humanBytes(n int64) string {
	switch {
	case n >= 1<<30:
		return fmt.Sprintf("%.2f GB", float64(n)/(1<<30))
	case n >= 1<<20:
		return fmt.Sprintf("%.1f MB", float64(n)/(1<<20))
	case n >= 1<<10:
		return fmt.Sprintf("%.0f KB", float64(n)/(1<<10))
	}
	return fmt.Sprintf("%d B", n)
}
