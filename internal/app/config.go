package app

import (
	"encoding/base64"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"strings"

	"hostswap/internal/netw"
	"hostswap/internal/store"
)

type StorageConfig struct {
	Kind string `json:"kind"` // "s3" (Cloudflare R2 or any S3-compatible) or "local" (testing only)
	store.S3Config
	LocalDir string `json:"local_dir,omitempty"`
}

func (s StorageConfig) Configured() bool {
	switch s.Kind {
	case "s3":
		return s.Endpoint != "" && s.Bucket != "" && s.AccessKey != "" && s.SecretKey != ""
	case "local":
		return s.LocalDir != ""
	}
	return false
}

func (s StorageConfig) Open() (store.Store, error) {
	switch s.Kind {
	case "s3":
		return store.NewS3(s.S3Config)
	case "local":
		return store.NewLocal(s.LocalDir)
	}
	return nil, errors.New("storage is not set up yet")
}

type Config struct {
	PlayerName  string                       `json:"player_name"`
	Storage     StorageConfig                `json:"storage"`
	Relay       netw.RelayConfig             `json:"relay"`
	DisableUPnP bool                         `json:"disable_upnp,omitempty"`
	Games       map[string]map[string]string `json:"games"`       // per-game settings for THIS PC
	LastSynced  map[string]string            `json:"last_synced"` // gameID -> tree hash last uploaded/downloaded here
	UploadMbps  float64                      `json:"upload_mbps,omitempty"`
}

func loadConfig(dir string) (Config, error) {
	c := Config{}
	b, err := os.ReadFile(filepath.Join(dir, "config.json"))
	if err != nil && !os.IsNotExist(err) {
		return c, err
	}
	if err == nil {
		if err := json.Unmarshal(b, &c); err != nil {
			return c, fmt.Errorf("config.json is corrupt: %w", err)
		}
	}
	if c.Games == nil {
		c.Games = map[string]map[string]string{}
	}
	if c.LastSynced == nil {
		c.LastSynced = map[string]string{}
	}
	return c, nil
}

func saveConfig(dir string, c Config) error {
	b, _ := json.MarshalIndent(c, "", "  ")
	return writeFileAtomic(filepath.Join(dir, "config.json"), b, 0o600)
}

func writeFileAtomic(p string, b []byte, perm os.FileMode) error {
	if err := os.MkdirAll(filepath.Dir(p), 0o700); err != nil {
		return err
	}
	tmp := p + ".tmp"
	if err := os.WriteFile(tmp, b, perm); err != nil {
		return err
	}
	return os.Rename(tmp, p)
}

// Invite codes let one friend set up storage + relay and share it with the group.
// They contain secrets, so they must be shared privately.
type invite struct {
	V       int              `json:"v"`
	Storage StorageConfig    `json:"storage"`
	Relay   netw.RelayConfig `json:"relay"`
}

const invitePrefix = "HOSTSWAP1-"

func encodeInvite(c Config) (string, error) {
	if !c.Storage.Configured() {
		return "", errors.New("set up storage first")
	}
	r := c.Relay
	r.FrpcPath = "" // machine-specific
	b, _ := json.Marshal(invite{V: 1, Storage: c.Storage, Relay: r})
	return invitePrefix + base64.RawURLEncoding.EncodeToString(b), nil
}

func decodeInvite(code string) (invite, error) {
	code = strings.TrimSpace(code)
	if !strings.HasPrefix(code, invitePrefix) {
		return invite{}, errors.New("that is not a HostSwap invite code")
	}
	b, err := base64.RawURLEncoding.DecodeString(strings.TrimPrefix(code, invitePrefix))
	if err != nil {
		return invite{}, errors.New("invite code is damaged (copy the whole thing)")
	}
	var inv invite
	if err := json.Unmarshal(b, &inv); err != nil || inv.V != 1 {
		return invite{}, errors.New("invite code is damaged or from a newer HostSwap")
	}
	return inv, nil
}
