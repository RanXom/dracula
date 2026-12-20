package main

import (
	"os"
	"testing"
	"time"
)

func TestReadProcSelf(t *testing.T) {
	s, err := ReadProc(os.Getpid(), time.Now())
	if err != nil {
		t.Fatal(err)
	}
	if s.RSSKB <= 0 {
		t.Fatalf("rss = %d", s.RSSKB)
	}
	if s.FDs <= 0 {
		t.Fatalf("fds = %d", s.FDs)
	}
}

func TestReadProcMissingPID(t *testing.T) {
	if _, err := ReadProc(-1, time.Now()); err == nil {
		t.Fatal("negative pid should fail")
	}
}

func TestSamplerCollectsAndStops(t *testing.T) {
	s := StartSampler(os.Getpid(), 5*time.Millisecond)
	time.Sleep(40 * time.Millisecond)
	samples := s.Stop()
	if len(samples) == 0 {
		t.Fatal("no samples collected")
	}
	if PeakRSS(samples) <= 0 {
		t.Fatalf("peak rss = %d", PeakRSS(samples))
	}
	if PeakRSS(nil) != 0 {
		t.Fatal("empty peak should be zero")
	}
}
func TestPeakRSSPicksMaximum(t *testing.T) {
	if got := PeakRSS([]ProcSample{{RSSKB: 10}, {RSSKB: 30}, {RSSKB: 20}}); got != 30 {
		t.Fatalf("peak = %d", got)
	}
}
