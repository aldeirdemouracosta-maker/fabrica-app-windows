package agent

import (
	"bytes"
	"context"
	"fmt"
	"os/exec"
	"runtime"
	"strings"
	"time"
)

// Comandos só de leitura rodam sem perguntar.
var readOnly = []string{"git status", "git diff", "git log", "git branch", "ls", "dir", "pwd",
	"python --version", "python3 --version", "py --version", "node --version", "go version", "pip list", "pip show"}

func isReadOnly(cmd string) bool {
	c := strings.ToLower(strings.TrimSpace(cmd))
	if strings.ContainsAny(c, "|&;><`$") {
		return false
	}
	for _, r := range readOnly {
		if c == r || strings.HasPrefix(c, r+" ") {
			return true
		}
	}
	return false
}

func (s *Session) runCommand(ctx context.Context, command string) (string, bool) {
	command = strings.TrimSpace(command)
	if command == "" {
		return "ERRO: informe command", false
	}
	if s.Approve == nil {
		return "ERRO: rodar comandos está desligado nesta sessão.", false
	}
	if !isReadOnly(command) && !s.Approve(command) {
		return "O usuário NÃO permitiu este comando. Siga sem ele ou explique no finish o que ele precisa rodar.", false
	}
	cctx, cancel := context.WithTimeout(ctx, 3*time.Minute)
	defer cancel()
	var cmd *exec.Cmd
	if runtime.GOOS == "windows" {
		cmd = exec.CommandContext(cctx, "cmd", "/C", command)
	} else {
		cmd = exec.CommandContext(cctx, "sh", "-c", command)
	}
	cmd.Dir = s.Overlay.WS.Root
	hideConsole(cmd)
	var buf bytes.Buffer
	cmd.Stdout, cmd.Stderr = &buf, &buf
	err := cmd.Run()
	out := buf.String()
	if len(out) > 4000 {
		out = "[…]\n" + out[len(out)-4000:]
	}
	switch {
	case cctx.Err() == context.DeadlineExceeded:
		return fmt.Sprintf("Tempo esgotado (3 min).\n%s", out), false
	case err != nil:
		return fmt.Sprintf("Saiu com erro (%v):\n%s", err, out), false
	}
	if strings.TrimSpace(out) == "" {
		out = "(sem saída)"
	}
	return "OK:\n" + out, true
}
