from app.core.single_instance import acquire_instance_lock


def test_second_instance_is_refused_until_first_exits(tmp_path):
    first = acquire_instance_lock(tmp_path)
    assert first is not None
    assert acquire_instance_lock(tmp_path) is None   # outra janela já aberta
    first.unlock()
    assert acquire_instance_lock(tmp_path) is not None


def test_lock_left_by_dead_process_is_released(tmp_path):
    import socket
    (tmp_path / "fabrica.lock").write_text(f"999999\npython\n{socket.gethostname()}\n")
    assert acquire_instance_lock(tmp_path) is not None
