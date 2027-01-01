package main

import (
	"crypto/sha256"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"strconv"
	"sync"
)

var storeMutex sync.Mutex

const maxDocument = 64000000

type header struct {
	Name    string          `json:"name"`
	Version int             `json:"version"`
	Layers  json.RawMessage `json:"layers"`
}

func rootDir() (string, error) {
	if p := os.Getenv("FORGE_HOME"); p != "" {
		return p, nil
	}
	dir, e := os.UserConfigDir()
	return filepath.Join(dir, "LVCP", "DesignForge"), e
}
func revision(data []byte) string {
	if len(data) == 0 {
		return "empty"
	}
	return fmt.Sprintf("%x", sha256.Sum256(data))
}
func shelf(w http.ResponseWriter, r *http.Request) {
	storeMutex.Lock()
	defer storeMutex.Unlock()
	root, e := rootDir()
	fail := func() { http.Error(w, "Não foi possível acessar o acervo local", 500) }
	if e != nil {
		fail()
		return
	}
	n, e := strconv.Atoi(r.URL.Query().Get("slot"))
	if e != nil || n < 0 || n > 6 {
		http.Error(w, "Posição inválida", 400)
		return
	}
	file := filepath.Join(root, fmt.Sprintf("projeto-%d.forge", n))
	old, err := os.ReadFile(file)
	if err != nil && !os.IsNotExist(err) {
		fail()
		return
	}
	w.Header().Set("Content-Type", "application/json")
	ver := revision(old)
	w.Header().Set("X-Revision", ver)
	switch r.URL.Query().Get("op") {
	case "meta":
		var h header
		if len(old) > 0 && json.Unmarshal(old, &h) != nil {
			fail()
			return
		}
		json.NewEncoder(w).Encode(map[string]any{"name": h.Name, "revision": ver, "size": len(old)})
	case "read":
		if len(old) == 0 {
			io.WriteString(w, "null")
			return
		}
		w.Write(old)
	case "write", "clear":
		if ver != r.Header.Get("X-Revision") {
			http.Error(w, "Outra sessão alterou esta posição. Salve uma cópia ou reabra o acervo.", 409)
			return
		}
		if r.URL.Query().Get("op") == "clear" {
			if len(old) > 0 && os.Remove(file) != nil {
				fail()
				return
			}
			w.Header().Set("X-Revision", "empty")
			io.WriteString(w, "true")
			return
		}
		data, e := io.ReadAll(http.MaxBytesReader(w, r.Body, maxDocument))
		if e != nil {
			http.Error(w, "Projeto acima de 64 MB", 413)
			return
		}
		var h header
		if json.Unmarshal(data, &h) != nil || h.Version != 1 || len(h.Layers) == 0 || h.Layers[0] != '[' || h.Name == "" {
			http.Error(w, "Formato de projeto inválido", 400)
			return
		}
		if os.MkdirAll(root, 0700) != nil {
			fail()
			return
		}
		tmp, e := os.CreateTemp(root, ".gravando-*")
		if e != nil {
			fail()
			return
		}
		defer os.Remove(tmp.Name())
		_, e = tmp.Write(data)
		if e == nil {
			e = tmp.Sync()
		}
		closed := tmp.Close()
		if e != nil || closed != nil || os.Rename(tmp.Name(), file) != nil {
			fail()
			return
		}
		w.Header().Set("X-Revision", revision(data))
		io.WriteString(w, "true")
	default:
		http.Error(w, "Ação inválida", 400)
	}
}
