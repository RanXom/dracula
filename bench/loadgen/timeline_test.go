package main

import (
	"bytes"
	"strings"
	"testing"
	"time"
)

func TestTimelineBucketsPerSecond(t *testing.T) {
	r := NewRecorder()
	start := time.Unix(1000, 0)
	r.Start(start)
	for i := 0; i < 5; i++ {
		r.Record(start, start.Add(time.Duration(i)*100*time.Millisecond), 200, ErrNone, 0)
	}
	for i := 0; i < 3; i++ {
		r.Record(start, start.Add(1100*time.Millisecond), 500, ErrNone, 0)
	}
	r.Record(start, start.Add(1200*time.Millisecond), 0, ErrTimeout, 0)
	r.Stop(start.Add(3 * time.Second))
	rows := r.Timeline()
	if len(rows) != 2 {
		t.Fatalf("rows = %+v", rows)
	}
	if rows[0].Second != 0 || rows[0].Requests != 5 || rows[0].Goodput != 5 || rows[0].Errors != 0 {
		t.Fatalf("row0 = %+v", rows[0])
	}
	if rows[1].Second != 1 || rows[1].Requests != 4 || rows[1].Goodput != 0 || rows[1].Errors != 4 {
		t.Fatalf("row1 = %+v", rows[1])
	}
	csv := FormatTimelineCSV(rows)
	if !strings.Contains(csv, "second,requests,goodput,errors\n") || !strings.Contains(csv, "1,4,0,4\n") {
		t.Fatalf("csv:\n%s", csv)
	}
	var buf bytes.Buffer
	if err := WriteTimelineCSV(&buf, rows); err != nil || buf.String() != csv {
		t.Fatalf("write csv: %v %q", err, buf.String())
	}
}
func TestEmptyTimelineCSV(t *testing.T) {
	if got := FormatTimelineCSV(nil); got != "second,requests,goodput,errors\n" {
		t.Fatalf("empty csv = %q", got)
	}
}
