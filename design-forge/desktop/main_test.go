package main

import (
	"fmt"
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

func TestRouting(t *testing.T) {
	for _, s := range []struct {
		b, a  string
		valid bool
	}{
		{"http://example.com", "chat", false}, {"https://example.com/v1", "chat", true}, {"http://127.0.0.1:11434/v1", "models", true}, {"https://example.com", "queue", false}, {"http://localhost:8188", "view", true}, {"http://localhost.evil.invalid", "chat", false}, {"file:///tmp/x", "image", false}, {"https://user@host", "chat", false}, {"http://localhost", "unknown", false}} {
		_, _, e := target(Request{Base: s.b, Action: s.a})
		if (e == nil) != s.valid {
			t.Errorf("rota %s", s.b)
		}
	}
}
func TestBridge(t *testing.T) {
	origin := "http://127.0.0.1:30123"
	fake := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path != "/v1/chat/completions" || r.Header.Get("Authorization") != "Bearer local-test" {
			t.Error("formato incorreto")
		}
		io.WriteString(w, "ok")
	}))
	defer fake.Close()
	h := app(origin, "abc")
	for _, s := range []struct {
		o, k string
		code int
	}{{origin, "", 403}, {"https://example.com", "abc", 403}, {origin, "abc", 200}} {
		r := httptest.NewRequest("POST", origin+"/api", strings.NewReader(fmt.Sprintf(`{"base":"%s/v1","action":"chat","key":"local-test","payload":{}}`, fake.URL)))
		r.Header.Set("Origin", s.o)
		r.Header.Set("X-Forge", s.k)
		w := httptest.NewRecorder()
		h.ServeHTTP(w, r)
		if w.Code != s.code {
			t.Errorf("HTTP %d", w.Code)
		}
	}
}
