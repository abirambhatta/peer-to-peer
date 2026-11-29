// Package web serves HostSwap's UI on 127.0.0.1 only. Every API call must carry
// a per-run token, so other websites open in the browser cannot drive it.
package web

import (
	"context"
	"crypto/rand"
	"crypto/subtle"
	_ "embed"
	"encoding/hex"
	"encoding/json"
	"errors"
	"net"
	"net/http"
	"strings"
	"time"

	"hostswap/internal/app"
	"hostswap/internal/lock"
	"hostswap/internal/profile"
)

//go:embed index.html
var indexHTML string

const mask = "••••••••"

type Server struct {
	a     *app.App
	token string
	Quit  chan struct{}
}

func New(a *app.App) *Server {
	b := make([]byte, 16)
	_, _ = rand.Read(b)
	return &Server{a: a, token: hex.EncodeToString(b), Quit: make(chan struct{})}
}

func (s *Server) Handler() http.Handler {
	mux := http.NewServeMux()
	mux.HandleFunc("GET /{$}", s.index)
	api := func(pattern string, h func(*http.Request) (any, error)) {
		mux.HandleFunc(pattern, func(w http.ResponseWriter, r *http.Request) {
			if subtle.ConstantTimeCompare([]byte(r.Header.Get("X-HostSwap-Token")), []byte(s.token)) != 1 {
				http.Error(w, "forbidden", http.StatusForbidden)
				return
			}
			ctx, cancel := context.WithTimeout(r.Context(), 60*time.Second)
			defer cancel()
			v, err := h(r.WithContext(ctx))
			w.Header().Set("Content-Type", "application/json")
			w.Header().Set("Cache-Control", "no-store")
			if err != nil {
				w.WriteHeader(http.StatusBadRequest)
				body := map[string]any{"error": err.Error()}
				var held *lock.HeldError
				var stale *lock.StaleError
				switch {
				case errors.As(err, &held):
					body["held"] = held.Lock
				case errors.As(err, &stale):
					body["stale"] = stale.Lock
				}
				json.NewEncoder(w).Encode(body)
				return
			}
			if v == nil {
				v = map[string]bool{"ok": true}
			}
			json.NewEncoder(w).Encode(v)
		})
	}
	api("GET /api/state", s.state)
	api("GET /api/config", s.getConfig)
	api("POST /api/config", s.postConfig)
	api("POST /api/storage/test", func(r *http.Request) (any, error) { return nil, s.a.TestStorage(r.Context()) })
	api("GET /api/invite", func(*http.Request) (any, error) {
		c, err := s.a.ExportInvite()
		return map[string]string{"code": c}, err
	})
	api("POST /api/invite", func(r *http.Request) (any, error) {
		var b struct{ Code string }
		if err := decode(r, &b); err != nil {
			return nil, err
		}
		return nil, s.a.ImportInvite(b.Code)
	})
	api("GET /api/games/{id}/preflight", func(r *http.Request) (any, error) { return s.a.Preflight(r.Context(), r.PathValue("id")) })
	api("POST /api/games/{id}/settings", func(r *http.Request) (any, error) {
		var b map[string]string
		if err := decode(r, &b); err != nil {
			return nil, err
		}
		return nil, s.a.SetGameSettings(r.PathValue("id"), b)
	})
	api("POST /api/games/{id}/host", func(r *http.Request) (any, error) {
		var opt app.HostOptions
		if err := decode(r, &opt); err != nil {
			return nil, err
		}
		_, err := s.a.Host(r.Context(), r.PathValue("id"), opt)
		return nil, err
	})
	api("GET /api/games/{id}/versions", func(r *http.Request) (any, error) { return s.a.Versions(r.Context(), r.PathValue("id")) })
	api("POST /api/games/{id}/rollback", func(r *http.Request) (any, error) {
		var b struct{ Key string }
		if err := decode(r, &b); err != nil {
			return nil, err
		}
		return nil, s.a.Rollback(r.Context(), r.PathValue("id"), b.Key)
	})
	api("POST /api/profiles", func(r *http.Request) (any, error) {
		var p profile.Profile
		if err := decode(r, &p); err != nil {
			return nil, err
		}
		return nil, s.a.SaveProfile(r.Context(), p)
	})
	api("DELETE /api/profiles/{id}", func(r *http.Request) (any, error) { return nil, s.a.DeleteProfile(r.Context(), r.PathValue("id")) })
	api("POST /api/session/stop", func(*http.Request) (any, error) { return nil, s.a.Stop() })
	api("POST /api/session/kill", func(*http.Request) (any, error) { return nil, s.a.Kill() })
	api("POST /api/session/retry", func(*http.Request) (any, error) { return nil, s.a.RetryUpload(false) })
	api("POST /api/session/release", func(*http.Request) (any, error) { return nil, s.a.RetryUpload(true) })
	api("POST /api/session/command", func(r *http.Request) (any, error) {
		var b struct{ Line string }
		if err := decode(r, &b); err != nil {
			return nil, err
		}
		if strings.TrimSpace(b.Line) == "" {
			return nil, errors.New("empty command")
		}
		return nil, s.a.SendCommand(b.Line)
	})
	api("POST /api/pending/{action}", func(r *http.Request) (any, error) {
		msg, err := s.a.ResolvePending(r.Context(), r.PathValue("action") == "upload")
		return map[string]string{"message": msg}, err
	})
	api("POST /api/quit", func(*http.Request) (any, error) {
		if err := s.a.CanQuit(); err != nil {
			return nil, err
		}
		go func() { time.Sleep(300 * time.Millisecond); close(s.Quit) }()
		return nil, nil
	})
	return hostCheck(mux)
}

// hostCheck blocks DNS-rebinding attacks: only requests addressed to localhost are served.
func hostCheck(h http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		host, _, err := net.SplitHostPort(r.Host)
		if err != nil {
			host = r.Host
		}
		if host != "127.0.0.1" && host != "localhost" {
			http.Error(w, "forbidden host", http.StatusForbidden)
			return
		}
		w.Header().Set("X-Frame-Options", "DENY")
		w.Header().Set("Referrer-Policy", "no-referrer")
		h.ServeHTTP(w, r)
	})
}

func decode(r *http.Request, v any) error {
	dec := json.NewDecoder(http.MaxBytesReader(nil, r.Body, 1<<20))
	if err := dec.Decode(v); err != nil {
		return errors.New("bad request body: " + err.Error())
	}
	return nil
}

func (s *Server) index(w http.ResponseWriter, _ *http.Request) {
	w.Header().Set("Content-Type", "text/html; charset=utf-8")
	w.Header().Set("Cache-Control", "no-store")
	w.Header().Set("Content-Security-Policy", "default-src 'self'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; img-src 'self' data:")
	w.Write([]byte(strings.Replace(indexHTML, "{{TOKEN}}", s.token, 1)))
}

type stateResp struct {
	Configured bool             `json:"configured"`
	Player     string           `json:"player"`
	Games      []app.GameView   `json:"games"`
	GamesError string           `json:"games_error,omitempty"`
	Session    *app.SessionView `json:"session,omitempty"`
	Pending    *app.Pending     `json:"pending,omitempty"`
	Relay      bool             `json:"relay"`
	UPnP       bool             `json:"upnp"`
	DataDir    string           `json:"data_dir"`
}

func (s *Server) state(r *http.Request) (any, error) {
	c := s.a.Config()
	resp := stateResp{Configured: c.Storage.Configured() && c.PlayerName != "", Player: c.PlayerName,
		Pending: s.a.Pending(), Relay: c.Relay.Enabled, UPnP: !c.DisableUPnP, DataDir: s.a.Dir()}
	games, err := s.a.Games(r.Context())
	if err != nil {
		resp.GamesError = err.Error()
	}
	resp.Games = games
	if sess := s.a.Session(); sess != nil {
		v := sess.View()
		resp.Session = &v
	}
	return resp, nil
}

func (s *Server) getConfig(*http.Request) (any, error) {
	c := s.a.Config()
	if c.Storage.SecretKey != "" {
		c.Storage.SecretKey = mask
	}
	if c.Relay.Token != "" {
		c.Relay.Token = mask
	}
	c.Games, c.LastSynced = nil, nil
	return c, nil
}

func (s *Server) postConfig(r *http.Request) (any, error) {
	var c app.Config
	if err := decode(r, &c); err != nil {
		return nil, err
	}
	old := s.a.Config()
	if c.Storage.SecretKey == mask {
		c.Storage.SecretKey = old.Storage.SecretKey
	}
	if c.Relay.Token == mask {
		c.Relay.Token = old.Relay.Token
	}
	return nil, s.a.UpdateConfig(c)
}
