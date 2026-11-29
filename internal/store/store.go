// Package store is the shared cloud storage every friend's HostSwap talks to.
// It holds the lock, the "latest" pointer, world versions and shared game profiles.
package store

import (
	"context"
	"errors"
)

var (
	// ErrNotFound means the key does not exist.
	ErrNotFound = errors.New("not found")
	// ErrPrecondition means a conditional write lost a race (someone else changed the object first).
	ErrPrecondition = errors.New("precondition failed: object changed by someone else")
)

// Cond makes a write conditional. The zero value is an unconditional write.
type Cond struct {
	IfMatch     string // only write if the current ETag equals this
	IfNoneMatch bool   // only write if the key does not exist yet
}

// Object is a small object read fully into memory.
type Object struct {
	Data []byte
	ETag string
}

// Store is implemented by the S3/R2 backend and by a local-folder backend used in tests.
type Store interface {
	Get(ctx context.Context, key string) (Object, error)
	Put(ctx context.Context, key string, data []byte, cond Cond) (etag string, err error)
	PutFile(ctx context.Context, key, path string) error
	GetToFile(ctx context.Context, key, path string) error
	Delete(ctx context.Context, key string) error
	List(ctx context.Context, prefix string) ([]string, error)
}
