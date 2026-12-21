package main

import (
	"encoding/json"
	"strings"
	"testing"
	"time"
)

func TestPercentilesNearestRank(t *testing.T) {
	precise := []int64{1, 2, 3, 4, 5, 6, 7, 8, 9, 10}
	if got := percentile(precise, 50); got != 5 {
		t.Fatalf("p50 = %d", got)
	}
	if got := percentile(precise, 90); got != 9 {
		t.Fatalf("p90 = %d", got)
	}
	if got := percentile(precise, 99); got != 10 {
		t.Fatalf("p99 = %d", got)
	}
	if got := percentile(nil, 50); got != 0 {
		t.Fatalf("empty percentile = %d", got)
	}
	if got := percentile([]int64{7}, 99.9); got != 7 {
		t.Fatalf("single percentile = %d", got)
	}
}

func TestRecorderSummary(t *testing.T) {
	r := NewRecorder()
	start := time.Unix(100, 0)
	r.Start(start)
	for i := 0; i < 100; i++ {
		status := 200
		if i == 99 {
			status = 500
		}
		r.Record(start, start.Add(time.Duration(i+1)*time.Millisecond), status, ErrNone, 10)
	}
	r.Record(start, start.Add(50*time.Millisecond), 0, ErrTimeout, 0)
	r.Stop(start.Add(2 * time.Second))
	s := r.Summarize()
	if s.Requests != 101 || s.Goodput != 99 || s.Errors != 2 {
		t.Fatalf("counts = %+v", s)
	}
	if s.ErrorClasses["timeout"] != 1 || s.ErrorClasses["http_5xx"] != 1 {
		t.Fatalf("error classes = %v", s.ErrorClasses)
	}
	if s.StatusCodes[200] != 99 || s.StatusCodes[500] != 1 {
		t.Fatalf("status codes = %v", s.StatusCodes)
	}
	if s.RPS < 50 || s.RPS > 51 {
		t.Fatalf("rps = %v", s.RPS)
	}
	if s.P50Ns != 50*int64(time.Millisecond) {
		t.Fatalf("p50 = %d", s.P50Ns)
	}
	data, err := s.JSON()
	if err != nil {
		t.Fatal(err)
	}
	var decoded map[string]any
	if err := json.Unmarshal(data, &decoded); err != nil {
		t.Fatalf("json: %v", err)
	}
}

func TestSummaryMerge(t *testing.T) {
	a := Summary{Requests: 2, Goodput: 2, StatusCodes: map[int]int{200: 2}, ErrorClasses: map[string]int{}}
	b := Summary{Requests: 1, Goodput: 0, Errors: 1, StatusCodes: map[int]int{500: 1}, ErrorClasses: map[string]int{"http_5xx": 1}}
	got := a.Merge(b)
	if got.Requests != 3 || got.Goodput != 2 || got.Errors != 1 || got.StatusCodes[200] != 2 || got.StatusCodes[500] != 1 {
		t.Fatalf("merge = %+v", got)
	}
}
func TestRecorderEmptySummary(t *testing.T) {
	r := NewRecorder()
	s := r.Summarize()
	if s.Requests != 0 || s.RPS != 0 || s.P50Ns != 0 || s.DurationMs != 0 {
		t.Fatalf("empty summary = %+v", s)
	}
	if len(r.Timeline()) != 0 {
		t.Fatal("empty timeline should be empty")
	}
}

func TestRecorderIgnoresNegativeLatency(t *testing.T) {
	r := NewRecorder()
	start := time.Unix(100, 0)
	r.Start(start)
	r.Record(start.Add(time.Second), start, 200, ErrNone, 1)
	s := r.Summarize()
	if s.MaxNs != 0 || s.MeanNs != 0 {
		t.Fatalf("negative latency not clamped: %+v", s)
	}
}
func TestSummaryMergePreservesMapsAndIsRepeatable(t *testing.T) {
	a := Summary{Requests: 1, Goodput: 1, StatusCodes: map[int]int{200: 1}, ErrorClasses: map[string]int{}}
	b := Summary{Requests: 2, Goodput: 1, Errors: 1, StatusCodes: map[int]int{200: 1, 503: 1}, ErrorClasses: map[string]int{"http_5xx": 1}}
	first := a.Merge(b)
	second := a.Merge(b)
	if first.Requests != second.Requests || first.StatusCodes[503] != 1 || a.Requests != 1 {
		t.Fatalf("merge mutated inputs or drifted: first=%+v second=%+v a=%+v", first, second, a)
	}
}

func TestPercentileAtBoundaries(t *testing.T) {
	xs := []int64{1, 2, 3}
	if percentile(xs, 0) != 1 || percentile(xs, 100) != 3 {
		t.Fatalf("boundary percentiles wrong")
	}
}
func TestTimelineStartsAtZeroAfterStart(t *testing.T) {
	r := NewRecorder()
	start := time.Unix(500, 0)
	r.Start(start)
	r.Record(start, start.Add(0), 200, ErrNone, 0)
	r.Record(start, start.Add(2050*time.Millisecond), 200, ErrNone, 0)
	rows := r.Timeline()
	if len(rows) != 2 || rows[0].Second != 0 || rows[1].Second != 2 {
		t.Fatalf("timeline = %+v", rows)
	}
}
func BenchmarkRecorderRecord(b *testing.B) {
	r := NewRecorder()
	start := time.Unix(1, 0)
	r.Start(start)
	completed := start.Add(time.Millisecond)
	b.ReportAllocs()
	for i := 0; i < b.N; i++ {
		r.Record(start, completed, 200, ErrNone, 0)
	}
}
func TestSummaryJSONIncludesLabelAndPercentiles(t *testing.T) {
	s := Summary{Label: "case-a", Requests: 3, P99Ns: 42}
	data, err := s.JSON()
	if err != nil {
		t.Fatal(err)
	}
	text := string(data)
	if !strings.Contains(text, "\"label\": \"case-a\"") || !strings.Contains(text, "\"p99_ns\": 42") {
		t.Fatalf("json = %s", text)
	}
}
