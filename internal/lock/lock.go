// Package lock decides who hosts a world. The lock is one JSON object in shared
// storage. Every change is a compare-and-swap on its ETag, so two friends who
// click "Host" at the same moment cannot both win.
package lock

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"time"

	"hostswap/internal/store"
)

const (
	StateFree    = "free"
	StateHosting = "hosting"
)

type Address struct {
	Label string `json:"label"`
	Value string `json:"value"`
}

type Lock struct {
	State       string    `json:"state"`
	Host        string    `json:"host,omitempty"`
	SessionID   string    `json:"session_id,omitempty"`
	StartedAt   time.Time `json:"started_at,omitempty"`
	Heartbeat   time.Time `json:"heartbeat,omitempty"`
	Phase       string    `json:"phase,omitempty"`
	Addresses   []Address `json:"addresses,omitempty"`
	LastHost    string    `json:"last_host,omitempty"`
	LastEndedAt time.Time `json:"last_ended_at,omitempty"`
}

// Stale reports whether a hosting lock has stopped sending heartbeats.
func (l Lock) Stale(now time.Time, after time.Duration) bool {
	return l.State == StateHosting && now.Sub(l.Heartbeat) > after
}

// HeldError is returned when someone else is hosting.
type HeldError struct{ Lock Lock }

func (e *HeldError) Error() string { return fmt.Sprintf("%s is already hosting", e.Lock.Host) }

// StaleError is returned when the current host stopped responding. Taking over
// is allowed but must be confirmed, because their latest progress may be lost.
type StaleError struct{ Lock Lock }

func (e *StaleError) Error() string {
	return fmt.Sprintf("%s's session stopped responding (last heartbeat %s)", e.Lock.Host, e.Lock.Heartbeat.Format(time.RFC3339))
}

// ErrLost means our lock was taken over by someone else.
var ErrLost = errors.New("lost the host lock: someone else took over")

// Read returns the current lock. A missing lock object reads as free with an empty ETag.
func Read(ctx context.Context, st store.Store, key string) (Lock, string, error) {
	obj, err := st.Get(ctx, key)
	if errors.Is(err, store.ErrNotFound) {
		return Lock{State: StateFree}, "", nil
	}
	if err != nil {
		return Lock{}, "", err
	}
	var l Lock
	if err := json.Unmarshal(obj.Data, &l); err != nil {
		return Lock{}, "", fmt.Errorf("lock object is corrupt: %w", err)
	}
	if l.State == "" {
		l.State = StateFree
	}
	return l, obj.ETag, nil
}

func write(ctx context.Context, st store.Store, key string, l Lock, etag string) (string, error) {
	b, _ := json.MarshalIndent(l, "", "  ")
	cond := store.Cond{IfMatch: etag}
	if etag == "" {
		cond = store.Cond{IfNoneMatch: true}
	}
	return st.Put(ctx, key, b, cond)
}

// Acquire makes `host` the host. It returns *HeldError if someone else holds a
// live lock and *StaleError if their lock is stale and takeover was not allowed.
func Acquire(ctx context.Context, st store.Store, key, host, sessionID string, staleAfter time.Duration, allowTakeover bool, now func() time.Time) (Lock, string, error) {
	cur, etag, err := Read(ctx, st, key)
	if err != nil {
		return Lock{}, "", err
	}
	if cur.State == StateHosting && cur.SessionID != sessionID {
		if !cur.Stale(now(), staleAfter) {
			return Lock{}, "", &HeldError{Lock: cur}
		}
		if !allowTakeover {
			return Lock{}, "", &StaleError{Lock: cur}
		}
	}
	t := now()
	l := Lock{
		State:     StateHosting,
		Host:      host,
		SessionID: sessionID,
		StartedAt: t,
		Heartbeat: t,
		Phase:     "starting",
	}
	if cur.State == StateHosting {
		l.LastHost, l.LastEndedAt = cur.Host, cur.Heartbeat
	} else {
		l.LastHost, l.LastEndedAt = cur.LastHost, cur.LastEndedAt
	}
	newTag, err := write(ctx, st, key, l, etag)
	if errors.Is(err, store.ErrPrecondition) {
		// Someone else changed the lock between our read and write. Report who.
		cur2, _, rerr := Read(ctx, st, key)
		if rerr == nil && cur2.State == StateHosting {
			return Lock{}, "", &HeldError{Lock: cur2}
		}
		return Lock{}, "", err
	}
	if err != nil {
		return Lock{}, "", err
	}
	return l, newTag, nil
}

// Update rewrites our lock (heartbeat, phase, addresses). It returns ErrLost if
// the lock is no longer ours.
func Update(ctx context.Context, st store.Store, key, etag string, l Lock) (string, error) {
	newTag, err := write(ctx, st, key, l, etag)
	if errors.Is(err, store.ErrPrecondition) {
		return "", ErrLost
	}
	return newTag, err
}

// Release frees the lock if it is still ours.
func Release(ctx context.Context, st store.Store, key, etag string, l Lock, now time.Time) error {
	free := Lock{State: StateFree, LastHost: l.Host, LastEndedAt: now}
	_, err := Update(ctx, st, key, etag, free)
	return err
}
