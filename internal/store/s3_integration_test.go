package store

import (
	"bytes"
	"context"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"sync"
	"testing"
	"time"

	"github.com/aws/aws-sdk-go-v2/service/s3"
)

// Runs against a real S3-compatible service (Cloudflare R2, MinIO, ...):
//
//	HOSTSWAP_S3_ENDPOINT=https://<account>.r2.cloudflarestorage.com \
//	HOSTSWAP_S3_BUCKET=... HOSTSWAP_S3_ACCESS_KEY=... HOSTSWAP_S3_SECRET_KEY=... \
//	go test ./internal/store -run S3 -v
//
// Everything is written under a unique test prefix and deleted afterwards.
func s3FromEnv(t *testing.T) *S3 {
	ep := os.Getenv("HOSTSWAP_S3_ENDPOINT")
	if ep == "" {
		t.Skip("HOSTSWAP_S3_ENDPOINT not set")
	}
	cfg := S3Config{
		Endpoint: ep, Region: os.Getenv("HOSTSWAP_S3_REGION"), Bucket: os.Getenv("HOSTSWAP_S3_BUCKET"),
		AccessKey: os.Getenv("HOSTSWAP_S3_ACCESS_KEY"), SecretKey: os.Getenv("HOSTSWAP_S3_SECRET_KEY"),
		Prefix: fmt.Sprintf("hostswap-test-%d", time.Now().UnixNano()),
	}
	st, err := NewS3(cfg)
	if err != nil {
		t.Fatal(err)
	}
	if os.Getenv("HOSTSWAP_S3_CREATE_BUCKET") == "1" {
		_, _ = st.c.CreateBucket(context.Background(), &s3.CreateBucketInput{Bucket: &cfg.Bucket})
	}
	t.Cleanup(func() {
		keys, _ := st.List(context.Background(), "")
		for _, k := range keys {
			st.Delete(context.Background(), k)
		}
	})
	return st
}

func TestS3Contract(t *testing.T) {
	st := s3FromEnv(t)
	ctx := context.Background()

	if _, err := st.Get(ctx, "nope.json"); !errors.Is(err, ErrNotFound) {
		t.Fatalf("missing key: want ErrNotFound, got %v", err)
	}
	tag1, err := st.Put(ctx, "a/lock.json", []byte("v1"), Cond{IfNoneMatch: true})
	if err != nil {
		t.Fatal(err)
	}
	if _, err := st.Put(ctx, "a/lock.json", []byte("v2"), Cond{IfNoneMatch: true}); !errors.Is(err, ErrPrecondition) {
		t.Fatalf("create-only on existing key: want ErrPrecondition, got %v", err)
	}
	if _, err := st.Put(ctx, "a/lock.json", []byte("v2"), Cond{IfMatch: `"0123456789abcdef0123456789abcdef"`}); !errors.Is(err, ErrPrecondition) {
		t.Fatalf("CAS with wrong etag: want ErrPrecondition, got %v", err)
	}
	tag2, err := st.Put(ctx, "a/lock.json", []byte("v2"), Cond{IfMatch: tag1})
	if err != nil {
		t.Fatalf("CAS with right etag: %v", err)
	}
	obj, err := st.Get(ctx, "a/lock.json")
	if err != nil || string(obj.Data) != "v2" || obj.ETag != tag2 {
		t.Fatalf("get after CAS: %q %q %v (want etag %q)", obj.Data, obj.ETag, err, tag2)
	}

	src := filepath.Join(t.TempDir(), "big.zip")
	data := bytes.Repeat([]byte("world-data-"), 300000) // ~3.3 MB
	os.WriteFile(src, data, 0o644)
	if err := st.PutFile(ctx, "a/versions/1.zip", src); err != nil {
		t.Fatal(err)
	}
	dst := filepath.Join(t.TempDir(), "out.zip")
	if err := st.GetToFile(ctx, "a/versions/1.zip", dst); err != nil {
		t.Fatal(err)
	}
	got, _ := os.ReadFile(dst)
	if !bytes.Equal(got, data) {
		t.Fatal("downloaded file differs")
	}
	keys, err := st.List(ctx, "a/versions/")
	if err != nil || len(keys) != 1 || keys[0] != "a/versions/1.zip" {
		t.Fatalf("list: %v %v", keys, err)
	}
	if err := st.Delete(ctx, "a/versions/1.zip"); err != nil {
		t.Fatal(err)
	}
	if err := st.Delete(ctx, "a/versions/1.zip"); err != nil {
		t.Fatalf("deleting a missing key should be fine: %v", err)
	}
}

func TestS3OnlyOneCreatorWins(t *testing.T) {
	st := s3FromEnv(t)
	ctx := context.Background()
	var wg sync.WaitGroup
	var mu sync.Mutex
	wins := 0
	for i := 0; i < 10; i++ {
		wg.Add(1)
		go func(i int) {
			defer wg.Done()
			_, err := st.Put(ctx, "race/lock.json", []byte(fmt.Sprint(i)), Cond{IfNoneMatch: true})
			if err == nil {
				mu.Lock()
				wins++
				mu.Unlock()
			} else if !errors.Is(err, ErrPrecondition) {
				t.Errorf("unexpected: %v", err)
			}
		}(i)
	}
	wg.Wait()
	if wins != 1 {
		t.Fatalf("want exactly 1 winner, got %d", wins)
	}
}
