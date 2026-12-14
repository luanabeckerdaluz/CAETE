from pathlib import Path
from caete import grd
from CAETERun import CAETERun
import multiprocessing as mp
import os


def _tag_cell(cell: grd) -> grd:
    cell.visited = True
    cell.tag = f"processed_{cell.xyname}"
    return cell


def test__apply_func_to_gridcell_objs__single_item_uses_map(tmp_path):
    cells = [grd(295, 175, tmp_path)]
    log_file = tmp_path / "worker.log"

    result = CAETERun._apply_func_to_gridcell_objs(cells, _tag_cell, log_file)

    assert len(result) == 1
    assert isinstance(result[0], grd)
    assert result[0].visited is True
    assert result[0].tag == f"processed_{cells[0].xyname}"


def test__apply_func_to_gridcell_objs__empty_list_returns_empty(tmp_path):
    log_file = tmp_path / "worker.log"

    result = CAETERun._apply_func_to_gridcell_objs([], _tag_cell, log_file)

    assert result == []


def _worker_pid_and_tag(cell: grd) -> tuple[str, int]:
    cell.visited = True
    cell.tag = f"processed_{cell.xyname}"
    return (cell.xyname, os.getpid())


def test__apply_func_to_gridcell_objs__multiple_items_uses_spawn_pool(
    tmp_path, monkeypatch
):
    coords = [(295, 175), (300, 176), (305, 177)]
    cells = [grd(x, y, tmp_path) for x, y in coords]
    log_file = tmp_path / "worker.log"
    parent_pid = os.getpid()

    recorded = {"context_method": None, "pool_kwargs": None, "completed": False}
    real_get_context = mp.get_context

    class PoolSpy:
        def __init__(self, real_pool):
            self._real_pool = real_pool

        def __enter__(self):
            return self._real_pool.__enter__()

        def __exit__(self, exc_type, exc_val, exc_tb):
            return self._real_pool.__exit__(exc_type, exc_val, exc_tb)

        def map(self, func, iterable):
            return self._real_pool.map(func, iterable)

    def spy_get_context(method):
        recorded["context_method"] = method
        ctx = real_get_context(method)
        real_pool_cls = ctx.Pool

        def spy_pool(*args, **kwargs):
            recorded["pool_kwargs"] = {"args": args, "kwargs": kwargs}
            return PoolSpy(real_pool_cls(*args, **kwargs))

        monkeypatch.setattr(ctx, "Pool", spy_pool)
        return ctx

    import CAETERun as caeterun_mod
    monkeypatch.setattr(caeterun_mod.mp, "get_context", spy_get_context)
    monkeypatch.setattr(
        caeterun_mod.logger,
        "complete",
        lambda: recorded.__setitem__("completed", True),
    )

    # Se _worker_pid_and_tag retornar o objeto grd mutado ou tupla, adapte conforme sua func
    result = CAETERun._apply_func_to_gridcell_objs(cells, _worker_pid_and_tag, log_file)

    assert recorded["context_method"] == "spawn"
    assert recorded["pool_kwargs"] is not None
    assert recorded["pool_kwargs"]["kwargs"]["initializer"].__name__ == "setup_worker_file_logger"
    assert recorded["pool_kwargs"]["kwargs"]["initargs"] == (log_file,)
    assert recorded["completed"] is True

    worker_pids = {pid for _, pid in result}
    assert len(result) == 3
    assert parent_pid not in worker_pids