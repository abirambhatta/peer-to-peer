package saves

import (
	"archive/zip"
	"errors"
	"os"
	"path/filepath"
	"testing"
	"time"
)

func write(t *testing.T, p, s string) {
	t.Helper()
	if err := os.MkdirAll(filepath.Dir(p), 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(p, []byte(s), 0o644); err != nil {
		t.Fatal(err)
	}
}

func TestPackRestoreRoundTripBacksUpLocalCopy(t *testing.T) {
	a, b, backup := t.TempDir(), t.TempDir(), t.TempDir()
	inc := []string{"world", "server.properties", "missing.txt"}
	write(t, filepath.Join(a, "world/level.dat"), "A-level")
	write(t, filepath.Join(a, "world/region/r.0.0.mca"), "A-region")
	write(t, filepath.Join(a, "world/session.lock"), "lock")
	write(t, filepath.Join(a, "server.properties"), "motd=hi")
	write(t, filepath.Join(a, "eula.txt"), "not synced")

	zipPath := filepath.Join(t.TempDir(), "w.zip")
	info, err := Pack(a, inc, []string{"session.lock"}, zipPath)
	if err != nil {
		t.Fatal(err)
	}
	if info.Files != 3 {
		t.Fatalf("want 3 files (lock excluded, eula not included), got %d", info.Files)
	}

	write(t, filepath.Join(b, "world/level.dat"), "B-old-level")
	write(t, filepath.Join(b, "world/stale.dat"), "B-stale")
	n, err := Restore(zipPath, b, inc, backup)
	if err != nil {
		t.Fatal(err)
	}
	if n != 1 {
		t.Fatalf("want 1 entry backed up, got %d", n)
	}
	got, _ := os.ReadFile(filepath.Join(b, "world/level.dat"))
	if string(got) != "A-level" {
		t.Fatalf("restore wrong: %q", got)
	}
	if _, err := os.Stat(filepath.Join(b, "world/stale.dat")); !os.IsNotExist(err) {
		t.Fatal("stale file from the old local world should be gone from the live save")
	}
	old, _ := os.ReadFile(filepath.Join(backup, "world/stale.dat"))
	if string(old) != "B-stale" {
		t.Fatal("old local world must be kept in the backup folder")
	}
	ha, _ := TreeHash(a, inc, []string{"session.lock"})
	hb, _ := TreeHash(b, inc, []string{"session.lock"})
	if ha != hb || ha != info.TreeHash {
		t.Fatalf("tree hashes differ: %s %s %s", ha, hb, info.TreeHash)
	}
}

func TestTreeHashIgnoresTimestamps(t *testing.T) {
	d := t.TempDir()
	write(t, filepath.Join(d, "w/x"), "1")
	h1, _ := TreeHash(d, []string{"w"}, nil)
	future := time.Now().Add(time.Hour)
	os.Chtimes(filepath.Join(d, "w/x"), future, future)
	h2, _ := TreeHash(d, []string{"w"}, nil)
	if h1 != h2 || h1 == "" {
		t.Fatal("hash should depend on content only")
	}
	write(t, filepath.Join(d, "w/x"), "2")
	h3, _ := TreeHash(d, []string{"w"}, nil)
	if h3 == h1 {
		t.Fatal("hash should change with content")
	}
}

func TestRestoreRejectsZipSlipAndForeignEntries(t *testing.T) {
	for _, name := range []string{"../evil.txt", "other/thing.txt"} {
		zp := filepath.Join(t.TempDir(), "bad.zip")
		f, _ := os.Create(zp)
		zw := zip.NewWriter(f)
		w, _ := zw.Create(name)
		w.Write([]byte("x"))
		zw.Close()
		f.Close()
		root := t.TempDir()
		write(t, filepath.Join(root, "world/keep"), "keep")
		if _, err := Restore(zp, root, []string{"world"}, t.TempDir()); err == nil {
			t.Fatalf("%q should be rejected", name)
		}
		if _, err := os.Stat(filepath.Join(root, "world/keep")); err != nil {
			t.Fatal("rejected archive must not touch the local save")
		}
	}
}

func TestPackWithNoSave(t *testing.T) {
	_, err := Pack(t.TempDir(), []string{"world"}, nil, filepath.Join(t.TempDir(), "z.zip"))
	if !errors.Is(err, ErrNoSave) {
		t.Fatalf("want ErrNoSave, got %v", err)
	}
}

func TestWaitQuiet(t *testing.T) {
	d := t.TempDir()
	write(t, filepath.Join(d, "w/x"), "1")
	go func() {
		for i := 0; i < 3; i++ {
			time.Sleep(30 * time.Millisecond)
			write(t, filepath.Join(d, "w/x"), string(rune('a'+i))+"more")
		}
	}()
	start := time.Now()
	if err := WaitQuiet(d, []string{"w"}, nil, 150*time.Millisecond, 10*time.Millisecond, 3*time.Second); err != nil {
		t.Fatal(err)
	}
	if time.Since(start) < 200*time.Millisecond {
		t.Fatal("returned before writes settled")
	}
}

func TestCopyTreeFallback(t *testing.T) {
	src, dst := t.TempDir(), filepath.Join(t.TempDir(), "b")
	write(t, filepath.Join(src, "a/b.txt"), "hello")
	if err := copyTree(src, dst); err != nil {
		t.Fatal(err)
	}
	got, _ := os.ReadFile(filepath.Join(dst, "a/b.txt"))
	if string(got) != "hello" {
		t.Fatal("copy failed")
	}
}
