package lock

import (
	"context"
	"errors"
	"fmt"
	"sync"
	"testing"
	"time"

	"hostswap/internal/store"
)

func newStore(t *testing.T) store.Store {
	st, err := store.NewLocal(t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	return st
}

func TestOnlyOneWinnerWhenEveryoneClicksHostAtOnce(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	var wg sync.WaitGroup
	var mu sync.Mutex
	winners := 0
	for i := 0; i < 25; i++ {
		wg.Add(1)
		go func(i int) {
			defer wg.Done()
			_, _, err := Acquire(ctx, st, "g/lock.json", fmt.Sprintf("p%d", i), fmt.Sprintf("s%d", i), time.Minute, false, time.Now)
			if err == nil {
				mu.Lock()
				winners++
				mu.Unlock()
				return
			}
			var held *HeldError
			if !errors.As(err, &held) && !errors.Is(err, store.ErrPrecondition) {
				t.Errorf("unexpected error: %v", err)
			}
		}(i)
	}
	wg.Wait()
	if winners != 1 {
		t.Fatalf("want exactly 1 host, got %d", winners)
	}
}

func TestStaleLockNeedsExplicitTakeover(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	t0 := time.Date(2026, 11, 23, 20, 0, 0, 0, time.UTC)
	if _, _, err := Acquire(ctx, st, "k", "aryan", "s1", 3*time.Minute, false, func() time.Time { return t0 }); err != nil {
		t.Fatal(err)
	}
	later := func() time.Time { return t0.Add(2 * time.Minute) }
	_, _, err := Acquire(ctx, st, "k", "rahul", "s2", 3*time.Minute, true, later)
	var held *HeldError
	if !errors.As(err, &held) {
		t.Fatalf("live lock must not be taken even with takeover: %v", err)
	}
	muchLater := func() time.Time { return t0.Add(10 * time.Minute) }
	_, _, err = Acquire(ctx, st, "k", "rahul", "s2", 3*time.Minute, false, muchLater)
	var stale *StaleError
	if !errors.As(err, &stale) || stale.Lock.Host != "aryan" {
		t.Fatalf("want StaleError naming aryan, got %v", err)
	}
	l, _, err := Acquire(ctx, st, "k", "rahul", "s2", 3*time.Minute, true, muchLater)
	if err != nil || l.Host != "rahul" || l.LastHost != "aryan" {
		t.Fatalf("takeover failed: %+v %v", l, err)
	}
}

func TestOldHostLearnsItLostTheLock(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	t0 := time.Now()
	l, tag, err := Acquire(ctx, st, "k", "aryan", "s1", time.Minute, false, func() time.Time { return t0 })
	if err != nil {
		t.Fatal(err)
	}
	if _, _, err := Acquire(ctx, st, "k", "rahul", "s2", time.Minute, true, func() time.Time { return t0.Add(time.Hour) }); err != nil {
		t.Fatal(err)
	}
	l.Heartbeat = time.Now()
	if _, err := Update(ctx, st, "k", tag, l); !errors.Is(err, ErrLost) {
		t.Fatalf("want ErrLost, got %v", err)
	}
	if err := Release(ctx, st, "k", tag, l, time.Now()); !errors.Is(err, ErrLost) {
		t.Fatalf("old host must not be able to release the new host's lock: %v", err)
	}
	cur, _, _ := Read(ctx, st, "k")
	if cur.Host != "rahul" {
		t.Fatalf("lock should still be rahul's: %+v", cur)
	}
}

func TestReleaseThenNextPersonHosts(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	l, tag, err := Acquire(ctx, st, "k", "aryan", "s1", time.Minute, false, time.Now)
	if err != nil {
		t.Fatal(err)
	}
	if err := Release(ctx, st, "k", tag, l, time.Now()); err != nil {
		t.Fatal(err)
	}
	l2, _, err := Acquire(ctx, st, "k", "rahul", "s2", time.Minute, false, time.Now)
	if err != nil || l2.LastHost != "aryan" {
		t.Fatalf("%+v %v", l2, err)
	}
}
