package app

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"time"

	"hostswap/internal/lock"
	"hostswap/internal/proc"
)

// Pending records a hosting session that started on this PC. If HostSwap is
// closed or crashes mid-session, this file lets the next start recover it.
type Pending struct {
	GameID    string    `json:"game_id"`
	SessionID string    `json:"session_id"`
	StartedAt time.Time `json:"started_at"`
}

func pendingPath(dir string) string { return filepath.Join(dir, "pending.json") }

func loadPending(dir string) (*Pending, error) {
	b, err := os.ReadFile(pendingPath(dir))
	if err != nil {
		return nil, err
	}
	var p Pending
	if err := json.Unmarshal(b, &p); err != nil {
		return nil, err
	}
	return &p, nil
}

func savePending(dir string, p *Pending) error {
	b, _ := json.Marshal(p)
	return writeFileAtomic(pendingPath(dir), b, 0o600)
}

func clearPending(dir string) { _ = os.Remove(pendingPath(dir)) }

func (a *App) Pending() *Pending {
	a.mu.Lock()
	defer a.mu.Unlock()
	return a.pending
}

// ResolvePending finishes a session that was interrupted on this PC.
// upload=true uploads this PC's save (as the latest if we still hold the lock,
// otherwise as a conflict copy). upload=false just releases our lock if we still hold it.
func (a *App) ResolvePending(ctx context.Context, upload bool) (string, error) {
	pend := a.Pending()
	if pend == nil {
		return "", errors.New("nothing to recover")
	}
	st, err := a.store()
	if err != nil {
		return "", err
	}
	p, err := a.Profile(ctx, pend.GameID)
	if err != nil {
		return "", err
	}
	if running := proc.Running(p.Launch.WaitProcess); len(running) > 0 {
		return "", fmt.Errorf("close %v first", running)
	}
	r, err := p.Resolve(a.gameSettings(pend.GameID))
	if err != nil {
		return "", err
	}
	key := gameKey(pend.GameID, "lock.json")
	l, tag, err := lock.Read(ctx, st, key)
	if err != nil {
		return "", err
	}
	ours := l.State == lock.StateHosting && l.SessionID == pend.SessionID
	var msgs []string
	logf := func(_ string, f string, args ...any) { msgs = append(msgs, fmt.Sprintf(f, args...)) }
	if upload {
		stillHost := func() error {
			if !ours {
				return lock.ErrLost
			}
			l.Heartbeat = a.now()
			newTag, err := lock.Update(ctx, st, key, tag, l)
			if err != nil {
				ours = false
				return err
			}
			tag = newTag
			return nil
		}
		if err := a.uploadSave(ctx, st, r, pend.GameID, pend.SessionID, a.Config().PlayerName, "recovered", stillHost, logf); err != nil {
			return "", err
		}
	}
	if ours {
		if err := lock.Release(ctx, st, key, tag, l, a.now()); err != nil {
			logf("", "could not release lock: %v", err)
		} else {
			logf("", "Released the host lock.")
		}
	}
	clearPending(a.dir)
	a.mu.Lock()
	a.pending = nil
	a.mu.Unlock()
	out := ""
	for _, m := range msgs {
		out += m + "\n"
	}
	return out, nil
}

func fileSHA(p string) (string, error) {
	f, err := os.Open(p)
	if err != nil {
		return "", err
	}
	defer f.Close()
	h := sha256.New()
	if _, err := io.Copy(h, f); err != nil {
		return "", err
	}
	return hex.EncodeToString(h.Sum(nil)), nil
}
