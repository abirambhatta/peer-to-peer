// Package netw makes a hosted game reachable: UPnP port opening on the host's
// router, and an frp relay fallback that always works.
package netw

import (
	"context"
	"errors"
	"fmt"
	"net"
	"strings"
	"sync"
	"time"

	"github.com/huin/goupnp/dcps/internetgateway2"

	"hostswap/internal/profile"
)

type portMapper interface {
	AddPortMappingCtx(ctx context.Context, remoteHost string, extPort uint16, proto string, intPort uint16, intClient string, enabled bool, desc string, lease uint32) error
	DeletePortMappingCtx(ctx context.Context, remoteHost string, extPort uint16, proto string) error
	GetExternalIPAddressCtx(ctx context.Context) (string, error)
	LocalAddr() net.IP
}

// UPnPMapping is a set of ports opened on the router.
type UPnPMapping struct {
	c          portMapper
	ports      []profile.Port
	lease      uint32
	desc       string
	ExternalIP string
	InternalIP string
}

var cgnat = mustCIDR("100.64.0.0/10")

func mustCIDR(s string) *net.IPNet {
	_, n, err := net.ParseCIDR(s)
	if err != nil {
		panic(err)
	}
	return n
}

// IsPublic reports whether friends on the internet could reach this IP.
func IsPublic(ip net.IP) bool {
	if ip == nil || ip.IsPrivate() || ip.IsLoopback() || ip.IsLinkLocalUnicast() || ip.IsUnspecified() {
		return false
	}
	if ip4 := ip.To4(); ip4 != nil && cgnat.Contains(ip4) {
		return false
	}
	return true
}

func discover(ctx context.Context) (portMapper, error) {
	type res struct {
		m   portMapper
		err error
	}
	var wg sync.WaitGroup
	ch := make(chan res, 3)
	try := func(f func(context.Context) ([]portMapper, error)) {
		defer wg.Done()
		ms, err := f(ctx)
		if len(ms) > 0 {
			ch <- res{m: ms[0]}
			return
		}
		ch <- res{err: err}
	}
	wg.Add(3)
	go try(func(ctx context.Context) ([]portMapper, error) {
		cs, _, err := internetgateway2.NewWANIPConnection2ClientsCtx(ctx)
		out := make([]portMapper, len(cs))
		for i, c := range cs {
			out[i] = c
		}
		return out, err
	})
	go try(func(ctx context.Context) ([]portMapper, error) {
		cs, _, err := internetgateway2.NewWANIPConnection1ClientsCtx(ctx)
		out := make([]portMapper, len(cs))
		for i, c := range cs {
			out[i] = c
		}
		return out, err
	})
	go try(func(ctx context.Context) ([]portMapper, error) {
		cs, _, err := internetgateway2.NewWANPPPConnection1ClientsCtx(ctx)
		out := make([]portMapper, len(cs))
		for i, c := range cs {
			out[i] = c
		}
		return out, err
	})
	go func() { wg.Wait(); close(ch) }()
	for r := range ch {
		if r.m != nil {
			return r.m, nil
		}
	}
	return nil, errors.New("no UPnP router found (UPnP may be turned off in the router settings)")
}

// OpenPorts asks the router to forward the game's ports to this PC.
func OpenPorts(ctx context.Context, ports []profile.Port, desc string) (*UPnPMapping, error) {
	ctx, cancel := context.WithTimeout(ctx, 8*time.Second)
	defer cancel()
	c, err := discover(ctx)
	if err != nil {
		return nil, err
	}
	extIP, err := c.GetExternalIPAddressCtx(ctx)
	if err != nil {
		return nil, fmt.Errorf("router did not report its internet address: %w", err)
	}
	if !IsPublic(net.ParseIP(extIP)) {
		return nil, fmt.Errorf("router's internet address %s is not public (double router or carrier-grade NAT); opening ports here won't help, use the relay", extIP)
	}
	local := c.LocalAddr()
	if local == nil {
		return nil, errors.New("could not tell which local address the router sees")
	}
	m := &UPnPMapping{c: c, ports: ports, desc: desc, ExternalIP: extIP, InternalIP: local.String()}
	// Some routers refuse permanent (lease 0) mappings; fall back to a 2-hour lease that Renew refreshes.
	for _, lease := range []uint32{0, 7200} {
		m.lease = lease
		if err = m.add(ctx); err == nil {
			return m, nil
		}
	}
	m.Close()
	return nil, fmt.Errorf("router refused to open ports: %w", err)
}

func (m *UPnPMapping) add(ctx context.Context) error {
	for _, p := range m.ports {
		err := m.c.AddPortMappingCtx(ctx, "", uint16(p.Port), strings.ToUpper(p.Proto), uint16(p.Port), m.InternalIP, true, m.desc, m.lease)
		if err != nil {
			return fmt.Errorf("%d/%s: %w", p.Port, p.Proto, err)
		}
	}
	return nil
}

// Renew refreshes leased mappings. Call it periodically while hosting.
func (m *UPnPMapping) Renew(ctx context.Context) error {
	if m == nil || m.lease == 0 {
		return nil
	}
	ctx, cancel := context.WithTimeout(ctx, 8*time.Second)
	defer cancel()
	return m.add(ctx)
}

// Close removes the port forwards.
func (m *UPnPMapping) Close() {
	if m == nil {
		return
	}
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	for _, p := range m.ports {
		_ = m.c.DeletePortMappingCtx(ctx, "", uint16(p.Port), strings.ToUpper(p.Proto))
	}
}

// LANAddress returns this PC's address on the home network.
func LANAddress() string {
	conn, err := net.Dial("udp", "192.0.2.1:9") // no packets are sent for UDP dial
	if err != nil {
		return ""
	}
	defer conn.Close()
	return conn.LocalAddr().(*net.UDPAddr).IP.String()
}
