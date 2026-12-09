//go:build windows

package gates

import (
	"errors"
	"os/exec"
	"syscall"
)

// hideWindow evita a janela preta do console a cada teste.
func hideWindow(cmd *exec.Cmd) {
	cmd.SysProcAttr = &syscall.SysProcAttr{HideWindow: true, CreationFlags: 0x08000000}
}

func errorsAs(err error, target any) bool { return errors.As(err, target) }
