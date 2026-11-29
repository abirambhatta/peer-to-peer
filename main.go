// HostSwap: one shared game world for a group of friends. Whoever starts first
// hosts; when they finish, the world is uploaded so anyone can host next time.
package main

import (
	"context"
	"errors"
	"flag"
	"fmt"
	"io"
	"log"
	"net"
	"net/http"
	"os"
	"os/signal"
	"path/filepath"
	"time"

	"hostswap/internal/app"
	"hostswap/internal/proc"
	"hostswap/internal/web"
)

var version = "dev"

func main() {
	defaultDir := "."
	if d, err := os.UserConfigDir(); err == nil {
		defaultDir = filepath.Join(d, "HostSwap")
	}
	port := flag.Int("port", 47615, "local port for the HostSwap window")
	dataDir := flag.String("data", defaultDir, "where HostSwap keeps its settings, backups and logs")
	noBrowser := flag.Bool("no-browser", false, "don't open the browser automatically")
	showVersion := flag.Bool("version", false, "print version and exit")
	flag.Parse()
	if *showVersion {
		fmt.Println("HostSwap", version)
		return
	}

	addr := fmt.Sprintf("127.0.0.1:%d", *port)
	url := "http://" + addr + "/"
	ln, err := net.Listen("tcp", addr)
	if err != nil {
		// Most likely HostSwap is already running: just show its window.
		if !*noBrowser {
			_ = proc.OpenURL(url)
		}
		fmt.Println("HostSwap is already running at", url)
		return
	}

	if err := os.MkdirAll(*dataDir, 0o700); err != nil {
		log.Fatal(err)
	}
	logFile, err := os.OpenFile(filepath.Join(*dataDir, "hostswap.log"), os.O_CREATE|os.O_WRONLY|os.O_APPEND, 0o600)
	if err == nil {
		log.SetOutput(io.MultiWriter(os.Stderr, logFile))
	}
	log.Printf("HostSwap %s starting, data in %s", version, *dataDir)

	a, err := app.New(*dataDir)
	if err != nil {
		log.Fatal(err)
	}
	srv := web.New(a)
	hs := &http.Server{Handler: srv.Handler(), ReadHeaderTimeout: 10 * time.Second}
	go func() {
		if err := hs.Serve(ln); err != nil && !errors.Is(err, http.ErrServerClosed) {
			log.Fatal(err)
		}
	}()
	log.Println("HostSwap is running at", url)
	if !*noBrowser {
		_ = proc.OpenURL(url)
	}

	sig := make(chan os.Signal, 1)
	signal.Notify(sig, os.Interrupt)
	select {
	case <-srv.Quit:
	case <-sig:
		if err := a.CanQuit(); err != nil {
			log.Printf("Interrupted while hosting: %v. The unfinished session will be offered for upload next time.", err)
		}
	}
	ctx, cancel := context.WithTimeout(context.Background(), 3*time.Second)
	defer cancel()
	_ = hs.Shutdown(ctx)
	log.Println("HostSwap stopped")
}
