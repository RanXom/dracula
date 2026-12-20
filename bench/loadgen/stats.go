package main

import (
	"encoding/json"
	"math"
	"sort"
	"sync"
	"time"
)

// ErrorClass groups transport and protocol failures.
type ErrorClass string

const (
	ErrNone     ErrorClass = ""
	ErrDial     ErrorClass = "dial"
	ErrWrite    ErrorClass = "write"
	ErrRead     ErrorClass = "read"
	ErrTimeout  ErrorClass = "timeout"
	ErrProtocol ErrorClass = "protocol"
	ErrHTTP4xx  ErrorClass = "http_4xx"
	ErrHTTP5xx  ErrorClass = "http_5xx"
	ErrOverload ErrorClass = "overload"
)

// Recorder collects latency and outcome samples from one run.
type Recorder struct {
	mu         sync.Mutex
	start      time.Time
	end        time.Time
	latencies  []int64
	statuses   map[int]int
	errors     map[ErrorClass]int
	bytes      int64
	duration   time.Duration
	buckets    map[int]TimelineBucket
}

// NewRecorder returns an empty recorder.
func NewRecorder() *Recorder {
	return &Recorder{statuses: map[int]int{}, errors: map[ErrorClass]int{}, buckets: map[int]TimelineBucket{}}
}

// Start marks the beginning of a timed period.
func (r *Recorder) Start(at time.Time) {
	r.mu.Lock()
	r.start = at
	r.mu.Unlock()
}

// Stop marks the end of a timed period.
func (r *Recorder) Stop(at time.Time) {
	r.mu.Lock()
	r.end = at
	r.duration = at.Sub(r.start)
	r.mu.Unlock()
}

// Record adds one completed request. Error class ErrNone means the transport worked.
func (r *Recorder) Record(scheduled time.Time, completed time.Time, status int, class ErrorClass, bytes int64) {
	lat := completed.Sub(scheduled)
	if lat < 0 {
		lat = 0
	}
	r.mu.Lock()
	r.latencies = append(r.latencies, lat.Nanoseconds())
	if status != 0 {
		r.statuses[status]++
	}
	if class != ErrNone {
		r.errors[class]++
	} else if status >= 500 {
		r.errors[ErrHTTP5xx]++
	} else if status >= 400 {
		r.errors[ErrHTTP4xx]++
	}
	r.bytes += bytes
	if !r.start.IsZero() {
		sec := int(completed.Sub(r.start) / time.Second)
		if sec < 0 {
			sec = 0
		}
		b := r.buckets[sec]
		b.Second = sec
		b.Requests++
		if class == ErrNone && status >= 200 && status < 300 {
			b.Goodput++
		}
		if class != ErrNone || status >= 400 {
			b.Errors++
		}
		r.buckets[sec] = b
	}
	r.mu.Unlock()
}

// Summary is a stable, JSON-friendly snapshot of one run.
type Summary struct {
	Label         string           `json:"label,omitempty"`
	Requests      int              `json:"requests"`
	Goodput       int              `json:"goodput"`
	Errors        int              `json:"errors"`
	ErrorClasses  map[string]int   `json:"error_classes"`
	StatusCodes   map[int]int      `json:"status_codes"`
	DurationMs    float64          `json:"duration_ms"`
	RPS           float64          `json:"rps"`
	GoodputRPS    float64          `json:"goodput_rps"`
	Bytes         int64            `json:"bytes"`
	MeanNs        float64          `json:"mean_ns"`
	P50Ns         int64            `json:"p50_ns"`
	P90Ns         int64            `json:"p90_ns"`
	P99Ns         int64            `json:"p99_ns"`
	P999Ns        int64            `json:"p999_ns"`
	MaxNs         int64            `json:"max_ns"`
}

func percentile(sorted []int64, p float64) int64 {
	if len(sorted) == 0 {
		return 0
	}
	rank := int(math.Ceil(p/100.0*float64(len(sorted)))) - 1
	if rank < 0 {
		rank = 0
	}
	if rank >= len(sorted) {
		rank = len(sorted) - 1
	}
	return sorted[rank]
}

// Summarize computes counts, rates and nearest-rank latency percentiles.
func (r *Recorder) Summarize() Summary {
	r.mu.Lock()
	defer r.mu.Unlock()
	n := len(r.latencies)
	s := Summary{Requests: n, Bytes: r.bytes}
	s.ErrorClasses = make(map[string]int, len(r.errors))
	for k, v := range r.errors {
		s.ErrorClasses[string(k)] = v
		s.Errors += v
	}
	s.StatusCodes = make(map[int]int, len(r.statuses))
	for k, v := range r.statuses {
		s.StatusCodes[k] = v
		if k >= 200 && k < 300 {
			s.Goodput += v
		}
	}
	if n == 0 {
		return s
	}
	sorted := make([]int64, n)
	copy(sorted, r.latencies)
	sort.Slice(sorted, func(i, j int) bool { return sorted[i] < sorted[j] })
	var sum int64
	for _, v := range sorted {
		sum += v
	}
	s.MeanNs = float64(sum) / float64(n)
	s.P50Ns = percentile(sorted, 50)
	s.P90Ns = percentile(sorted, 90)
	s.P99Ns = percentile(sorted, 99)
	s.P999Ns = percentile(sorted, 99.9)
	s.MaxNs = sorted[n-1]
	d := r.duration
	if d <= 0 && !r.start.IsZero() {
		d = r.end.Sub(r.start)
	}
	if d > 0 {
		sec := d.Seconds()
		s.DurationMs = float64(d.Microseconds()) / 1000.0
		s.RPS = float64(n) / sec
		s.GoodputRPS = float64(s.Goodput) / sec
	}
	return s
}

// JSON renders the summary as indented JSON.
func (s Summary) JSON() ([]byte, error) {
	return json.MarshalIndent(s, "", "  ")
}

// Merge returns the sum of s and other without mutating either input's maps.
func (s Summary) Merge(other Summary) Summary {
	out := s
	out.Requests += other.Requests
	out.Goodput += other.Goodput
	out.Errors += other.Errors
	out.Bytes += other.Bytes
	out.StatusCodes = make(map[int]int, len(s.StatusCodes)+len(other.StatusCodes))
	for k, v := range s.StatusCodes {
		out.StatusCodes[k] = v
	}
	for k, v := range other.StatusCodes {
		out.StatusCodes[k] += v
	}
	out.ErrorClasses = make(map[string]int, len(s.ErrorClasses)+len(other.ErrorClasses))
	for k, v := range s.ErrorClasses {
		out.ErrorClasses[k] = v
	}
	for k, v := range other.ErrorClasses {
		out.ErrorClasses[k] += v
	}
	return out
}

// TimelineBucket is one one-second slice of a run.
type TimelineBucket struct {
	Second   int `json:"second"`
	Requests int `json:"requests"`
	Goodput  int `json:"goodput"`
	Errors   int `json:"errors"`
}

// Timeline returns per-second buckets sorted by second.
func (r *Recorder) Timeline() []TimelineBucket {
	r.mu.Lock()
	defer r.mu.Unlock()
	out := make([]TimelineBucket, 0, len(r.buckets))
	for _, b := range r.buckets {
		out = append(out, b)
	}
	sort.Slice(out, func(i, j int) bool { return out[i].Second < out[j].Second })
	return out
}
