// Package ziputil importa projetos .zip com segurança e deixa o agente ler o
// conteúdo de arquivos .zip ("pacote.zip" lista; "pacote.zip!pasta/a.py" lê um arquivo).
package ziputil

import (
	"archive/zip"
	"bytes"
	"errors"
	"fmt"
	"io"
	"os"
	"path"
	"path/filepath"
	"sort"
	"strings"
)

const (
	maxFiles     = 20000
	maxTotal     = 2 << 30   // 2 GB descompactado
	maxFile      = 512 << 20 // 512 MB por arquivo
	maxReadBytes = 1 << 20   // leitura para o agente/tela
)

// safeName devolve o caminho limpo do item, ou erro se tentar sair da pasta.
func safeName(name string) (string, error) {
	n := strings.ReplaceAll(name, "\\", "/")
	if strings.HasPrefix(n, "/") || (len(n) > 1 && n[1] == ':') {
		return "", fmt.Errorf("caminho absoluto no ZIP: %s", name)
	}
	clean := path.Clean(n)
	if clean == ".." || strings.HasPrefix(clean, "../") {
		return "", fmt.Errorf("caminho que sai da pasta no ZIP: %s", name)
	}
	return clean, nil
}

// Extract descompacta zipPath numa pasta nova dentro de destParent e devolve a
// pasta do projeto. Se o ZIP tem uma única pasta de topo, ela vira o projeto.
// Recusa caminhos perigosos, links simbólicos e ZIPs gigantes.
func Extract(zipPath, destParent string) (string, error) {
	return extract(zipPath, destParent, "")
}

func extract(zipPath, destParent, into string) (string, error) {
	r, err := zip.OpenReader(zipPath)
	if err != nil {
		return "", fmt.Errorf("não consegui abrir o ZIP: %w", err)
	}
	defer r.Close()
	if len(r.File) > maxFiles {
		return "", fmt.Errorf("ZIP com arquivos demais (%d; limite %d)", len(r.File), maxFiles)
	}
	var total uint64
	tops := map[string]bool{}
	for _, f := range r.File {
		name, err := safeName(f.Name)
		if err != nil {
			return "", err
		}
		if f.Mode()&os.ModeSymlink != 0 {
			continue
		}
		if f.UncompressedSize64 > maxFile {
			return "", fmt.Errorf("arquivo grande demais no ZIP: %s", f.Name)
		}
		total += f.UncompressedSize64
		if name != "." && !strings.HasPrefix(name, "__MACOSX") {
			top, rest, _ := strings.Cut(name, "/")
			if rest == "" && !f.FileInfo().IsDir() {
				tops["\x00arquivo-solto"] = true
			} else {
				tops[top] = true
			}
		}
	}
	if total > maxTotal {
		return "", errors.New("ZIP grande demais (mais de 2 GB descompactado)")
	}
	strip := ""
	if len(tops) == 1 {
		for t := range tops {
			if t != "\x00arquivo-solto" {
				strip = t + "/"
			}
		}
	}
	if into != "" {
		return into, extractTo(r, strip, into, true)
	}
	base := strings.TrimSuffix(filepath.Base(zipPath), filepath.Ext(zipPath))
	if strip != "" {
		base = strings.TrimSuffix(strip, "/")
	}
	dest := uniqueDir(filepath.Join(destParent, base))
	if err := os.MkdirAll(dest, 0o755); err != nil {
		return "", err
	}
	if err := extractTo(r, strip, dest, false); err != nil {
		os.RemoveAll(dest)
		return "", err
	}
	return dest, nil
}

// ExtractInto descompacta o ZIP dentro de uma pasta que já existe (a do projeto),
// tirando a pasta única do topo, sem sobrescrever arquivos que já estão lá.
func ExtractInto(zipPath, dir string) error {
	_, err := extract(zipPath, "", dir)
	return err
}

func extractTo(r *zip.ReadCloser, strip, dest string, keep bool) error {
	for _, f := range r.File {
		name, _ := safeName(f.Name)
		if f.Mode()&os.ModeSymlink != 0 || strings.HasPrefix(name, "__MACOSX") || name == "." {
			continue
		}
		name = strings.TrimPrefix(name, strip)
		if name == "" || name == "." {
			continue
		}
		target := filepath.Join(dest, filepath.FromSlash(name))
		if rel, err := filepath.Rel(dest, target); err != nil || strings.HasPrefix(rel, "..") {
			return fmt.Errorf("caminho perigoso no ZIP: %s", f.Name)
		}
		if f.FileInfo().IsDir() {
			if err := os.MkdirAll(target, 0o755); err != nil {
				return err
			}
			continue
		}
		if _, err := os.Lstat(target); keep && err == nil {
			continue // já existe: não sobrescreve
		}
		if err := writeEntry(f, target); err != nil {
			return err
		}
	}
	return nil
}

func writeEntry(f *zip.File, target string) error {
	if err := os.MkdirAll(filepath.Dir(target), 0o755); err != nil {
		return err
	}
	rc, err := f.Open()
	if err != nil {
		return err
	}
	defer rc.Close()
	out, err := os.OpenFile(target, os.O_CREATE|os.O_WRONLY|os.O_TRUNC, 0o644)
	if err != nil {
		return err
	}
	_, err = io.Copy(out, io.LimitReader(rc, maxFile+1))
	if cerr := out.Close(); err == nil {
		err = cerr
	}
	return err
}

func uniqueDir(p string) string {
	if _, err := os.Stat(p); os.IsNotExist(err) {
		return p
	}
	for i := 2; ; i++ {
		c := fmt.Sprintf("%s-%d", p, i)
		if _, err := os.Stat(c); os.IsNotExist(err) {
			return c
		}
	}
}

// IsZip diz se o caminho é um .zip (pelo nome).
func IsZip(p string) bool { return strings.EqualFold(filepath.Ext(p), ".zip") }

// Split separa "pacote.zip!pasta/a.py" em ("pacote.zip", "pasta/a.py").
func Split(p string) (zipPath, inner string, ok bool) {
	i := strings.Index(strings.ToLower(p), ".zip!")
	if i < 0 {
		return "", "", false
	}
	return p[:i+4], strings.TrimPrefix(strings.ReplaceAll(p[i+5:], "\\", "/"), "/"), true
}

// List descreve o conteúdo do ZIP para o agente e para a tela.
func List(zipPath string) (string, error) {
	r, err := zip.OpenReader(zipPath)
	if err != nil {
		return "", fmt.Errorf("não consegui abrir o ZIP: %w", err)
	}
	defer r.Close()
	var lines []string
	var total uint64
	for _, f := range r.File {
		if f.FileInfo().IsDir() {
			continue
		}
		total += f.UncompressedSize64
		lines = append(lines, fmt.Sprintf("%s (%s)", f.Name, size(f.UncompressedSize64)))
	}
	sort.Strings(lines)
	head := fmt.Sprintf("ZIP com %d arquivo(s), %s descompactado. Para ler um: read_file \"%s!caminho/dentro\".\n",
		len(lines), size(total), filepath.Base(zipPath))
	if len(lines) > 400 {
		lines = append(lines[:400], fmt.Sprintf("[… mais %d arquivos]", len(lines)-400))
	}
	return head + strings.Join(lines, "\n"), nil
}

// Read lê um arquivo de texto de dentro do ZIP.
func Read(zipPath, inner string) (string, error) {
	r, err := zip.OpenReader(zipPath)
	if err != nil {
		return "", fmt.Errorf("não consegui abrir o ZIP: %w", err)
	}
	defer r.Close()
	want, err := safeName(inner)
	if err != nil {
		return "", err
	}
	for _, f := range r.File {
		if n, _ := safeName(f.Name); n == want && !f.FileInfo().IsDir() {
			if f.UncompressedSize64 > maxReadBytes {
				return "", fmt.Errorf("%s é grande demais para ler (%s)", inner, size(f.UncompressedSize64))
			}
			rc, err := f.Open()
			if err != nil {
				return "", err
			}
			defer rc.Close()
			b, err := io.ReadAll(io.LimitReader(rc, maxReadBytes))
			if err != nil {
				return "", err
			}
			if bytes.IndexByte(b[:min(len(b), 8000)], 0) >= 0 {
				return "", fmt.Errorf("%s é binário", inner)
			}
			return string(b), nil
		}
	}
	return "", fmt.Errorf("não existe %s dentro de %s", inner, filepath.Base(zipPath))
}

func size(n uint64) string {
	switch {
	case n >= 1<<20:
		return fmt.Sprintf("%.1f MB", float64(n)/(1<<20))
	case n >= 1<<10:
		return fmt.Sprintf("%d KB", n/(1<<10))
	}
	return fmt.Sprintf("%d B", n)
}
