// Command loadgen is a dependency-free HTTP/1.1 load generator for Dracula benchmarks.
//
// It speaks cleartext HTTP/1.1 over persistent or per-request TCP connections, supports
// closed-loop and fixed-rate open-loop scheduling, parses Content-Length, chunked and
// close-delimited responses, classifies failures, and reports nearest-rank latency
// percentiles plus Linux /proc samples for a server PID.
package main
