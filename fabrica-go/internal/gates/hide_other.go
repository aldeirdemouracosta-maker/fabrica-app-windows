//go:build !windows

package gates

import (
	"errors"
	"os/exec"
)

func hideWindow(*exec.Cmd) {}

func errorsAs(err error, target any) bool { return errors.As(err, target) }
