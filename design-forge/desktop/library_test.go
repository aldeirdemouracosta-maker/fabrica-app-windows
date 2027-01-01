package main

import (
	"net/http/httptest"
	"strings"
	"testing"
)

func TestLibrary(t *testing.T) {
	t.Setenv("FORGE_HOME", t.TempDir())
	origin := "http://127.0.0.1:3001"
	server := app(origin, "secret")
	post := func(op, slot, rev, body, token string, code int) (string, string) {
		t.Helper()
		r := httptest.NewRequest("POST", origin+"/shelf?op="+op+"&slot="+slot, strings.NewReader(body))
		r.Header.Set("Origin", origin)
		r.Header.Set("X-Forge", token)
		r.Header.Set("X-Revision", rev)
		w := httptest.NewRecorder()
		server.ServeHTTP(w, r)
		if w.Code != code {
			t.Fatalf("%s status %d want %d", op, w.Code, code)
		}
		return w.Header().Get("X-Revision"), w.Body.String()
	}
	doc := `{"version":1,"name":"ação","layers":[]}`
	post("read", "1", "", "", "", 403)
	post("read", "7", "", "", "secret", 400)
	post("write", "1", "empty", "{}", "secret", 400)
	rev, _ := post("write", "1", "empty", doc, "secret", 200)
	post("write", "1", "empty", doc, "secret", 409)
	_, got := post("read", "1", "", "", "secret", 200)
	if got != doc {
		t.Fatal("conteúdo divergente")
	}
	rev, _ = post("write", "1", rev, strings.ReplaceAll(doc, "ação", "teste"), "secret", 200)
	post("clear", "1", rev, "", "secret", 200)
	_, got = post("read", "1", "", "", "secret", 200)
	if got != "null" {
		t.Fatal(got)
	}
}
