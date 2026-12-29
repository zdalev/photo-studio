"""purge_orders: deletes data, so every test uses the scratch MEDIA_ROOT from conftest."""

from datetime import timedelta
from pathlib import Path

import pytest
from django.core.files.storage import default_storage
from django.core.management import CommandError, call_command
from django.utils import timezone

from orders.models import Order, Photo
from tests import images

pytestmark = pytest.mark.django_db
SECRETS = ("Тайно Име", "secret.person@example.com", "0899999999")


def make(status, number=None, **dates):
    order = Order.objects.create(
        name=SECRETS[0], email=SECRETS[1], phone=SECRETS[2], status=status, number=number
    )
    Order.objects.filter(pk=order.pk).update(**dates)
    upload = images.scene(name="a.jpg")
    Photo.objects.create(order=order, file=upload, original_name="a.jpg", size=upload.size)
    return order


def folder(order):
    return Path(default_storage.path(f"orders/{order.pk}"))


def ago(**kw):
    return timezone.now() - timedelta(**kw)


@pytest.fixture
def world(settings):
    settings.DRAFT_RETENTION_HOURS = 24
    settings.CLOSED_ORDER_RETENTION_DAYS = 90
    return {
        "old_draft": make("draft", created_at=ago(hours=25)),
        "fresh_draft": make("draft", created_at=ago(hours=1)),
        "old_closed": make("closed", "2024-00001", closed_at=ago(days=91)),
        "recent_closed": make("closed", "2026-00002", closed_at=ago(days=89)),
        "ancient_open": make(
            "ready", "2024-00003", created_at=ago(days=900), submitted_at=ago(days=730)
        ),
    }


def alive(world):
    return {k for k, o in world.items() if Order.objects.filter(pk=o.pk).exists()}


def test_dry_run_deletes_nothing_and_reports_numbers(world, capsys):
    call_command("purge_orders")
    out = capsys.readouterr().out
    assert alive(world) == set(world) and all(folder(o).is_dir() for o in world.values())
    assert "Биха се изтрили стари чернови: 1." in out
    assert "Биха се изтрили стари затворени поръчки: 1. Номера: 2024-00001." in out


def test_delete_removes_old_with_files_and_folders_keeps_the_rest(world, capsys):
    names = [p.file.name for p in world["old_closed"].photos.all()]
    thumbs = [p.thumbnail_name for p in world["old_closed"].photos.all()]
    call_command("purge_orders", "--delete")
    assert alive(world) == {"fresh_draft", "recent_closed", "ancient_open"}
    assert not any(default_storage.exists(n) for n in names + thumbs)
    assert not folder(world["old_draft"]).exists() and not folder(world["old_closed"]).exists()
    assert all(folder(world[k]).is_dir() for k in alive(world))
    assert "Изтрити стари чернови: 1." in capsys.readouterr().out


def test_output_has_no_personal_data(world, capsys):
    call_command("purge_orders")
    call_command("purge_orders", "--delete")
    out = capsys.readouterr().out
    assert not any(secret in out for secret in SECRETS)


def test_second_run_is_safe(world, capsys):
    call_command("purge_orders", "--delete")
    capsys.readouterr()
    call_command("purge_orders", "--delete")
    lines = capsys.readouterr().out.splitlines()
    assert lines == ["Изтрити стари чернови: 0.", "Изтрити стари затворени поръчки: 0."]
    assert alive(world) == {"fresh_draft", "recent_closed", "ancient_open"}


def test_cutoff_boundary_is_exact(settings, capsys):
    settings.CLOSED_ORDER_RETENTION_DAYS = 90
    now = timezone.now()
    inside = make("closed", "2026-00010", closed_at=now - timedelta(days=90, seconds=-60))
    older = make("closed", "2026-00011", closed_at=now - timedelta(days=90, seconds=60))
    at_cutoff = make("closed", "2026-00012", closed_at=now - timedelta(days=90))
    call_command("purge_orders", "--delete")
    # `now` inside the command is a little later, so "exactly 90 days" is already older
    assert Order.objects.filter(pk=inside.pk).exists()
    assert not Order.objects.filter(pk=older.pk).exists()
    assert not Order.objects.filter(pk=at_cutoff.pk).exists()


def test_closed_exactly_at_cutoff_is_kept(settings, monkeypatch):
    settings.CLOSED_ORDER_RETENTION_DAYS = 90
    now = timezone.now()
    monkeypatch.setattr(timezone, "now", lambda: now)
    edge = make("closed", "2026-00020", closed_at=now - timedelta(days=90))
    call_command("purge_orders", "--delete")
    assert Order.objects.filter(pk=edge.pk).exists()


def test_changed_setting_moves_the_cutoff(world, settings):
    settings.CLOSED_ORDER_RETENTION_DAYS = 30
    settings.DRAFT_RETENTION_HOURS = 0
    call_command("purge_orders", "--delete")
    assert alive(world) == {"ancient_open"}


def test_open_order_with_stale_closed_at_is_safe(settings):
    order = make("in_progress", "2024-00030", closed_at=ago(days=500))
    call_command("purge_orders", "--delete")
    assert Order.objects.filter(pk=order.pk).exists()


def test_filter_self_check_fails_loudly(world, monkeypatch):
    # a broken filter (status filter lost) must raise before anything is deleted
    real = Order.objects.filter

    def broken(*args, **kwargs):
        kwargs.pop("status", None)
        return real(*args, **kwargs)

    monkeypatch.setattr(Order.objects, "filter", broken)
    with pytest.raises(CommandError):
        call_command("purge_orders", "--delete")
    monkeypatch.undo()
    assert alive(world) == set(world)


def test_order_folder_with_unknown_file_stays(world):
    order = world["old_draft"]
    (folder(order) / "unknown.txt").write_text("keep")
    call_command("purge_orders", "--delete")
    assert not Order.objects.filter(pk=order.pk).exists()
    assert (folder(order) / "unknown.txt").exists()


def test_deleting_an_order_removes_its_folder():
    order = make("new", "2026-00040")
    assert folder(order).is_dir()
    order.delete()
    assert not folder(order).exists()
