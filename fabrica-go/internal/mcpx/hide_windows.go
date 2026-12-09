//go:build windows

package mcpx

import (
	"os/exec"
	"syscall"
)

// hideConsole evita a janela preta do npx atrás do Fábrica.
func hideConsole(cmd *exec.Cmd) {
	cmd.SysProcAttr = &syscall.SysProcAttr{HideWindow: true, CreationFlags: 0x08000000}
}
