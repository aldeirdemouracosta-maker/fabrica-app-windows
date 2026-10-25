package engine

import (
	"io/fs"

	"path/filepath"
	"strings"

	"fabrica/internal/workspace"
	"fabrica/internal/ziputil"
)

// docExt são arquivos que não contam como código ao decidir se o projeto está "vazio".
var docExt = map[string]bool{".md": true, ".txt": true, ".png": true, ".jpg": true, ".jpeg": true,
	".gif": true, ".ico": true, ".pdf": true, "": true}

// lonelyZips devolve os .zip de um projeto que não tem código fora deles
// (ex.: a pasta só tem tatu-escavador.zip). Nesse caso a IA não teria o que ler.
func lonelyZips(root string) []string {
	var zips []string
	code := false
	_ = filepath.WalkDir(root, func(p string, d fs.DirEntry, err error) error {
		if code {
			return filepath.SkipAll
		}
		if err != nil {
			return nil
		}
		if d.IsDir() {
			if p != root && (workspace.SkipDirs[d.Name()] || strings.HasPrefix(d.Name(), ".")) {
				return filepath.SkipDir
			}
			return nil
		}
		ext := strings.ToLower(filepath.Ext(p))
		switch {
		case ext == ".zip":
			zips = append(zips, p)
		case !docExt[ext] && !strings.HasPrefix(d.Name(), "."):
			code = true
		}
		return nil
	})
	if code {
		return nil
	}
	return zips
}

// unpackLonelyZips descompacta no próprio projeto os .zip de um projeto sem código,
// sem sobrescrever nada. O .zip continua lá.
func (e *Engine) unpackLonelyZips(root string) {
	for _, z := range lonelyZips(root) {
		if err := ziputil.ExtractInto(z, root); err != nil {
			e.ui.Emit("notice", "Não consegui descompactar "+filepath.Base(z)+": "+err.Error())
			continue
		}
		e.ui.Emit("notice", "O projeto só tinha "+filepath.Base(z)+": descompactei aqui para a IA poder trabalhar (o .zip continua na pasta).")
	}
}
