package app

import (
	"context"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"hostswap/internal/lock"
	"hostswap/internal/profile"
	"hostswap/internal/store"
)

// fakeGame is a "dedicated server" that appends a line to world/level.dat and exits.
func fakeGame() profile.Profile {
	return profile.Profile{
		ID: "fakegame", Name: "Fake Game", Mode: profile.ModeDedicated,
		Settings: []profile.Setting{{Key: "server_dir", Kind: "dir"}, {Key: "tag", Kind: "text"}, {Key: "secs", Kind: "text", Default: "0.2"}},
		Save:     profile.SaveSpec{Root: "{server_dir}", Include: []string{"world"}},
		Launch: profile.LaunchSpec{
			Exe:  "/bin/sh",
			Args: []string{"-c", `mkdir -p world && echo "$1" >> world/level.dat && sleep "$2"`, "sh", "{tag}", "{secs}"},
			Cwd:  "{server_dir}",
		},
		Ports: []profile.Port{{Port: 25999, Proto: "tcp"}},
	}
}

type friend struct {
	app       *App
	serverDir string
}

func newFriend(t *testing.T, name, storeDir string) *friend {
	return newFriendWith(t, name, StorageConfig{Kind: "local", LocalDir: storeDir})
}

func newFriendWith(t *testing.T, name string, sc StorageConfig) *friend {
	t.Helper()
	a, err := New(t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	a.T = Timings{Heartbeat: 50 * time.Millisecond, StaleAfter: time.Second, AppearTimeout: 2 * time.Second,
		Poll: 50 * time.Millisecond, Quiet: 100 * time.Millisecond, QuietTimeout: 2 * time.Second, SnapshotQuiet: 100 * time.Millisecond}
	if err := a.UpdateConfig(Config{PlayerName: name, DisableUPnP: true, Storage: sc}); err != nil {
		t.Fatal(err)
	}
	f := &friend{app: a, serverDir: t.TempDir()}
	if err := a.SetGameSettings("fakegame", map[string]string{"server_dir": f.serverDir, "tag": name}); err != nil {
		t.Fatal(err)
	}
	return f
}

func (f *friend) world(t *testing.T) string {
	b, err := os.ReadFile(filepath.Join(f.serverDir, "world", "level.dat"))
	if err != nil {
		t.Fatal(err)
	}
	return strings.TrimSpace(string(b))
}

func waitDone(t *testing.T, s *Session) {
	t.Helper()
	deadline := time.Now().Add(10 * time.Second)
	for s.Active() {
		if time.Now().After(deadline) {
			t.Fatalf("session stuck in phase %s; log: %+v", s.Phase(), s.View().Log)
		}
		time.Sleep(20 * time.Millisecond)
	}
	if v := s.View(); v.Phase != PhaseDone {
		t.Fatalf("session ended in %s: %s\n%+v", v.Phase, v.Error, v.Log)
	}
}

func TestFriendsTakeTurnsHostingTheSameWorld(t *testing.T) {
	sc := StorageConfig{Kind: "local", LocalDir: t.TempDir()}
	takeTurns(t, newFriendWith(t, "Aryan", sc), newFriendWith(t, "Rahul", sc))
}

// Same scenario over a real S3-compatible service (R2/MinIO); see store/s3_integration_test.go for env vars.
func TestFriendsTakeTurnsOverS3(t *testing.T) {
	if os.Getenv("HOSTSWAP_S3_ENDPOINT") == "" {
		t.Skip("HOSTSWAP_S3_ENDPOINT not set")
	}
	sc := StorageConfig{Kind: "s3", S3Config: store.S3Config{
		Endpoint: os.Getenv("HOSTSWAP_S3_ENDPOINT"), Region: os.Getenv("HOSTSWAP_S3_REGION"), Bucket: os.Getenv("HOSTSWAP_S3_BUCKET"),
		AccessKey: os.Getenv("HOSTSWAP_S3_ACCESS_KEY"), SecretKey: os.Getenv("HOSTSWAP_S3_SECRET_KEY"),
		Prefix: fmt.Sprintf("hostswap-apptest-%d", time.Now().UnixNano()),
	}}
	aryan := newFriendWith(t, "Aryan", sc)
	t.Cleanup(func() {
		st, _ := sc.Open()
		keys, _ := st.List(context.Background(), "")
		for _, k := range keys {
			st.Delete(context.Background(), k)
		}
	})
	takeTurns(t, aryan, newFriendWith(t, "Rahul", sc))
}

func takeTurns(t *testing.T, aryan, rahul *friend) {
	ctx := context.Background()
	if err := aryan.app.SaveProfile(ctx, fakeGame()); err != nil {
		t.Fatal(err)
	}

	// Day 1: Aryan hosts first. No world exists anywhere yet.
	s, err := aryan.app.Host(ctx, "fakegame", HostOptions{})
	if err != nil {
		t.Fatal(err)
	}
	waitDone(t, s)
	if got := aryan.world(t); got != "Aryan" {
		t.Fatalf("day1 world = %q", got)
	}

	// Day 2: Rahul hosts and must get Aryan's world, then adds to it.
	s, err = rahul.app.Host(ctx, "fakegame", HostOptions{})
	if err != nil {
		t.Fatal(err)
	}
	waitDone(t, s)
	if got := rahul.world(t); got != "Aryan\nRahul" {
		t.Fatalf("day2 world = %q", got)
	}

	// Day 3: Aryan's local copy is behind. Preflight should say so, then hosting downloads Rahul's progress.
	pf, err := aryan.app.Preflight(ctx, "fakegame")
	if err != nil {
		t.Fatal(err)
	}
	if pf.LocalState != "behind" {
		t.Fatalf("preflight local state = %q", pf.LocalState)
	}
	s, err = aryan.app.Host(ctx, "fakegame", HostOptions{})
	if err != nil {
		t.Fatal(err)
	}
	waitDone(t, s)
	if got := aryan.world(t); got != "Aryan\nRahul\nAryan" {
		t.Fatalf("day3 world = %q", got)
	}
	backups, _ := filepath.Glob(filepath.Join(aryan.app.Dir(), "local-backups", "fakegame", "*", "world", "level.dat"))
	if len(backups) != 1 {
		t.Fatalf("Aryan's old local copy should have been backed up, found %d", len(backups))
	}

	vs, err := rahul.app.Versions(ctx, "fakegame")
	if err != nil || len(vs) != 3 {
		t.Fatalf("want 3 versions, got %d (%v)", len(vs), err)
	}
	games, _ := rahul.app.Games(ctx)
	for _, g := range games {
		if g.ID == "fakegame" && (g.Lock == nil || g.Lock.State != lock.StateFree || g.Lock.LastHost != "Aryan") {
			t.Fatalf("lock should be free with last host Aryan: %+v", g.Lock)
		}
	}
}

func TestSecondFriendIsToldWhoIsHostingAndWhereToJoin(t *testing.T) {
	ctx := context.Background()
	storeDir := t.TempDir()
	aryan := newFriend(t, "Aryan", storeDir)
	rahul := newFriend(t, "Rahul", storeDir)
	if err := aryan.app.SaveProfile(ctx, fakeGame()); err != nil {
		t.Fatal(err)
	}
	aryan.app.SetGameSettings("fakegame", map[string]string{"server_dir": aryan.serverDir, "tag": "Aryan", "secs": "1.5"})
	s, err := aryan.app.Host(ctx, "fakegame", HostOptions{})
	if err != nil {
		t.Fatal(err)
	}
	time.Sleep(400 * time.Millisecond)
	_, err = rahul.app.Host(ctx, "fakegame", HostOptions{})
	var held *lock.HeldError
	if !errors.As(err, &held) || held.Lock.Host != "Aryan" {
		t.Fatalf("Rahul should be told Aryan is hosting, got %v", err)
	}
	if len(held.Lock.Addresses) == 0 {
		t.Fatal("lock should publish a join address")
	}
	waitDone(t, s)
}

func TestCrashedSessionIsRecoveredOnNextStart(t *testing.T) {
	ctx := context.Background()
	storeDir := t.TempDir()
	aryan := newFriend(t, "Aryan", storeDir)
	if err := aryan.app.SaveProfile(ctx, fakeGame()); err != nil {
		t.Fatal(err)
	}
	st, _ := store.NewLocal(storeDir)

	// Simulate: Aryan was hosting, played, and HostSwap died before uploading.
	_, _, err := lock.Acquire(ctx, st, "games/fakegame/lock.json", "Aryan", "crashed-session", time.Second, false, time.Now)
	if err != nil {
		t.Fatal(err)
	}
	savePending(aryan.app.Dir(), &Pending{GameID: "fakegame", SessionID: "crashed-session", StartedAt: time.Now()})
	os.MkdirAll(filepath.Join(aryan.serverDir, "world"), 0o755)
	os.WriteFile(filepath.Join(aryan.serverDir, "world", "level.dat"), []byte("unsaved progress"), 0o644)

	restarted, err := New(aryan.app.Dir())
	if err != nil {
		t.Fatal(err)
	}
	if restarted.Pending() == nil {
		t.Fatal("restart should notice the unfinished session")
	}
	if _, err := restarted.Host(ctx, "fakegame", HostOptions{}); err == nil {
		t.Fatal("hosting must be blocked until the unfinished session is resolved")
	}
	if _, err := restarted.ResolvePending(ctx, true); err != nil {
		t.Fatal(err)
	}
	l, _, _ := lock.Read(ctx, st, "games/fakegame/lock.json")
	if l.State != lock.StateFree {
		t.Fatalf("lock should be released: %+v", l)
	}
	latest, _ := readLatest(ctx, st, "fakegame")
	if latest == nil || latest.Kind != "recovered" {
		t.Fatalf("recovered world should be the latest: %+v", latest)
	}
}

func TestCrashedHostWhoWasTakenOverUploadsAConflictCopy(t *testing.T) {
	ctx := context.Background()
	storeDir := t.TempDir()
	aryan := newFriend(t, "Aryan", storeDir)
	if err := aryan.app.SaveProfile(ctx, fakeGame()); err != nil {
		t.Fatal(err)
	}
	st, _ := store.NewLocal(storeDir)
	t0 := time.Now().Add(-time.Hour)
	lock.Acquire(ctx, st, "games/fakegame/lock.json", "Aryan", "old", time.Second, false, func() time.Time { return t0 })
	// Rahul took over the stale lock.
	if _, _, err := lock.Acquire(ctx, st, "games/fakegame/lock.json", "Rahul", "new", time.Second, true, time.Now); err != nil {
		t.Fatal(err)
	}
	savePending(aryan.app.Dir(), &Pending{GameID: "fakegame", SessionID: "old"})
	os.MkdirAll(filepath.Join(aryan.serverDir, "world"), 0o755)
	os.WriteFile(filepath.Join(aryan.serverDir, "world", "level.dat"), []byte("aryan's late progress"), 0o644)
	restarted, _ := New(aryan.app.Dir())
	if _, err := restarted.ResolvePending(ctx, true); err != nil {
		t.Fatal(err)
	}
	keys, _ := st.List(ctx, "games/fakegame/conflicts/")
	if len(keys) != 1 {
		t.Fatalf("want one conflict copy, got %v", keys)
	}
	l, _, _ := lock.Read(ctx, st, "games/fakegame/lock.json")
	if l.Host != "Rahul" || l.State != lock.StateHosting {
		t.Fatalf("Rahul's lock must be untouched: %+v", l)
	}
	if latest, _ := readLatest(ctx, st, "fakegame"); latest != nil {
		t.Fatalf("conflict copy must not become latest: %+v", latest)
	}
}

func TestRollbackAndInvite(t *testing.T) {
	ctx := context.Background()
	storeDir := t.TempDir()
	aryan := newFriend(t, "Aryan", storeDir)
	aryan.app.SaveProfile(ctx, fakeGame())
	for i := 0; i < 2; i++ {
		s, err := aryan.app.Host(ctx, "fakegame", HostOptions{})
		if err != nil {
			t.Fatal(err)
		}
		waitDone(t, s)
		time.Sleep(1100 * time.Millisecond) // version names have 1-second resolution
	}
	vs, _ := aryan.app.Versions(ctx, "fakegame")
	if len(vs) != 2 {
		t.Fatalf("want 2 versions, got %d", len(vs))
	}
	oldest := vs[len(vs)-1]
	if err := aryan.app.Rollback(ctx, "fakegame", oldest.Key); err != nil {
		t.Fatal(err)
	}
	st, _ := store.NewLocal(storeDir)
	latest, _ := readLatest(ctx, st, "fakegame")
	if latest.Key != oldest.Key || latest.Kind != "rollback" {
		t.Fatalf("rollback didn't take: %+v", latest)
	}

	code, err := aryan.app.ExportInvite()
	if err != nil {
		t.Fatal(err)
	}
	newcomer, _ := New(t.TempDir())
	if err := newcomer.ImportInvite(code); err != nil {
		t.Fatal(err)
	}
	if newcomer.Config().Storage.LocalDir != storeDir {
		t.Fatal("invite did not carry storage settings")
	}
	if err := newcomer.TestStorage(ctx); err != nil {
		t.Fatalf("storage self-test: %v", err)
	}
}
