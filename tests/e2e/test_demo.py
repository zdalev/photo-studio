"""Demo videos: client on a phone, then staff on a desktop. Run: pytest -m demo.

test_phase_1_demo and test_full_demo (Phase 1 + 2) write .tmp/demo/client.webm, staff.webm (the
last run wins) and, if ffmpeg exists, demo-phase-1.mp4 / demo-phase-2.mp4. Each test removes only
raw/ and its own mp4, so the other video stays.
Fake data only; every step asserts what the page shows, so a UI change fails loudly.
"""

import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest
from django.core import mail

pytestmark = pytest.mark.demo

OUT = Path(__file__).resolve().parent.parent.parent / ".tmp" / "demo"
PHONE = {"width": 390, "height": 844}
DESKTOP = {"width": 1280, "height": 800}

_CAPTION_JS = """text => {
  document.getElementById('demo-caption')?.remove();
  const d = document.createElement('div');
  d.id = 'demo-caption';
  d.textContent = text;
  d.style.cssText = 'position:fixed;left:0;right:0;bottom:0;z-index:2147483647;' +
    'padding:14px 16px;background:rgba(20,20,30,.88);color:#fff;text-align:center;' +
    'font:600 18px/1.3 sans-serif;pointer-events:none';
  document.body.appendChild(d);
}"""


def caption(page, text, seconds=3):
    """Show a Bulgarian caption band at the bottom and hold it long enough to read."""
    assert any("\u0400" <= ch <= "\u04ff" for ch in text)
    page.evaluate(_CAPTION_JS, text)
    page.wait_for_timeout(int(seconds * 1000))


def type_into(page, selector, text):
    page.click(selector)
    page.locator(selector).press_sequentially(text, delay=60)


def recorded_context(browser, size):
    OUT.mkdir(parents=True, exist_ok=True)
    return browser.new_context(
        viewport=size,
        record_video_dir=str(OUT / "raw"),
        record_video_size=size,
        reduced_motion="reduce",
        locale="bg-BG",
    )


def finish(context, page, target):
    video = page.video
    context.close()  # the file is written on close
    video.save_as(str(OUT / target))


def seed_other_orders(service):
    from django.utils import timezone

    from orders.models import Order, Photo
    from tests.images import scene

    rows = [
        ("Мария Георгиева", "new"),
        ("Георги Димитров", "in_progress"),
        ("Елена Иванова", "ready"),
        ("Петър Стоянов", "closed"),
    ]
    for i, (name, status) in enumerate(rows):
        order = Order.objects.create(
            name=name,
            email=f"client{i}@example.com",
            phone="0888 111 222",
            service=service,
            description="Моля, обработка на снимките.",
            privacy_accepted_at=timezone.now(),
            confirmation_sent=True,
            alert_sent=True,
        )
        order.submit()
        if status != "new":
            order.status = status
            order.save(update_fields=["status"])
        if status == "closed":
            order.close()
        data = scene(i, (900, 600), f"IMG_{i}.jpg")
        Photo.objects.create(order=order, file=data, original_name=data.name, size=data.size)


def client_intro(page, url, service_name):
    """Phase 2 part of the client side: the services, the footer buttons and the contacts."""
    assert service_name in page.inner_text(".services")
    caption(page, "Началната страница показва услугите на студиото", 3.5)
    page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
    assert page.is_visible(".footer-links") and page.is_visible(".button-social")
    caption(page, "Долу на всяка страница има бутони към социалните мрежи и връзки", 4)
    page.click("text=Контакти")
    page.wait_for_url("**/kontakti/")
    assert page.is_visible("a[href^='tel:']") and page.is_visible("a[href^='mailto:']")
    caption(page, "Контакти: телефон и имейл на фирмата", 3.5)
    page.click(".site-logo")
    page.wait_for_url(url + "/")


def client_privacy(page, url):
    """Phase 2: the privacy page, opened through the consent link of the order form."""
    page.goto(url + "/porachka/")
    page.evaluate("document.querySelector(\"a[href='/poveritelnost/']\").removeAttribute('target')")
    caption(page, "До съгласието има връзка към страницата за поверителност", 3)
    page.click("a[href='/poveritelnost/']")
    page.wait_for_url("**/poveritelnost/")
    assert "csrftoken" in page.inner_text("body")
    caption(page, "Тя обяснява какви данни се пазят и колко време", 4)
    page.evaluate("window.scrollTo(0, 700)")
    caption(page, "Всички данни и снимки в това видео са измислени", 3)


def client_walkthrough(browser, url, photos, service_name, full=False):
    context = recorded_context(browser, PHONE)
    page = context.new_page()
    page.goto(url + "/")
    assert "Направи поръчка" in page.inner_text("body")
    caption(page, "Клиентът отваря сайта на фотостудиото", 3)
    if full:
        client_intro(page, url, service_name)
    page.click("text=Направи поръчка")
    page.wait_for_url("**/porachka/")
    caption(page, "Форма за поръчка: клиентът въвежда данните си", 2)
    type_into(page, "#id_name", "Иван Петров")
    type_into(page, "#id_email", "ivan.petrov@example.com")
    type_into(page, "#id_phone", "+359 88 123 4567")
    page.select_option("#id_service", label=service_name)
    type_into(page, "#id_description", "Моля, обработка на трите снимки.")
    caption(page, "Избира услуга и качва три снимки", 2)
    page.set_input_files("#id_photos", photos[:3])
    assert "3 избрани снимки" in page.inner_text(".file-status")
    page.wait_for_timeout(1500)
    page.click("#submit-button")
    page.wait_for_selector(".field-error")
    assert "Без съгласие" in page.inner_text("body")
    caption(page, "Без съгласие поръчката не минава - ясно съобщение на български", 4)
    page.set_input_files("#id_photos", photos[:3])  # the browser drops files on a failed post
    page.check("#id_privacy")
    caption(page, "Клиентът слага съгласие и продължава", 2)
    page.click("#submit-button")
    page.wait_for_url("**/porachka/pregled/")
    page.wait_for_selector(".thumbs img")
    assert len(page.query_selector_all(".thumbs li")) == 3
    caption(page, "Преглед преди изпращане: малки снимки на всичко качено", 3)
    page.click("text=Премахни >> nth=0")
    page.wait_for_selector(".thumbs img")
    assert len(page.query_selector_all(".thumbs li")) == 2
    caption(page, "Може да се махне снимка...", 2.5)
    page.set_input_files("#id_photos", photos[3])
    page.click("text=Добави снимките")
    page.wait_for_function("document.querySelectorAll('.thumbs li').length == 3")
    caption(page, "...и да се добави друга", 2.5)
    page.click(".send-form .button")
    page.wait_for_url("**/porachka/blagodarim/")
    assert "Номерът" in page.inner_text("body")
    caption(page, "Готово! Клиентът получава номер на поръчката", 3.5)
    customer = mail.outbox[0]
    page.set_content(customer.alternatives[0][0])
    caption(page, "И имейл с потвърждение", 3.5)
    if full:
        assert "+359" in page.inner_text("body")  # company phone from site.toml
        caption(page, "Имейлът вече показва телефона и имейла на фирмата", 3.5)
        client_privacy(page, url)
    finish(context, page, "client.webm")


def download_zip(page, number, photo_count):
    """Click the ZIP link (filmed), save the file and check one NN_ entry per photo."""
    link = page.get_by_role("link", name="Свали всички снимки (ZIP)")
    link.scroll_into_view_if_needed()
    caption(page, "'Свали всички снимки (ZIP)' - всички снимки на поръчката наведнъж", 2.5)
    with page.expect_download() as info:
        link.click()
    target = OUT / f"{number}.zip"
    info.value.save_as(str(target))
    with zipfile.ZipFile(target) as zf:
        names = zf.namelist()
    target.unlink()
    assert len(names) == photo_count
    assert all(n[:3] == f"{i:02d}_" for i, n in enumerate(sorted(names), 1)), names
    caption(page, "Файлът е свален: по един файл за всяка снимка, подредени по номер", 3.5)


def staff_walkthrough(browser, url, alert_html, number, full=False, photo_count=3):
    context = recorded_context(browser, DESKTOP)
    page = context.new_page()
    page.set_content(alert_html)
    caption(page, "Студиото получава имейл за новата поръчка", 3.5)
    page.goto(url + "/admin/", wait_until="networkidle")
    caption(page, "Служителят влиза в администрацията", 2)
    type_into(page, "#id_username", "studio")
    type_into(page, "#id_password", "studio-pass")
    page.click("input[type=submit]")
    page.wait_for_selector("text=Отворени поръчки")
    caption(page, "Меню: отворени и затворени поръчки", 2.5)
    page.click("text=Отворени поръчки")
    page.wait_for_selector("#result_list")
    assert number in page.inner_text("#result_list")
    assert "Петър Стоянов" not in page.inner_text("body")
    caption(page, "Отворени поръчки - най-новата е най-отгоре", 3)
    page.click(f"#result_list >> text={number}")
    page.wait_for_selector(".inline-group img")
    assert "Иван Петров" in page.inner_text("body")
    caption(page, "Поръчката: данни на клиента и снимките му", 3.5)
    page.select_option("#id_status", label="В работа")
    type_into(page, "#id_internal_notes", "Започнах обработката, снимките са добри.")
    caption(page, "Статус 'В работа' и вътрешна бележка", 2.5)
    page.click("input[name=_save]")
    page.wait_for_selector("#result_list")
    page.click(f"#result_list >> text={number}")
    page.select_option("#id_status", label="Готова")
    caption(page, "После статус 'Готова'", 2.5)
    page.click("input[name=_save]")
    page.wait_for_selector("#result_list")
    page.click(f"#result_list >> text={number}")
    if full:
        download_zip(page, number, photo_count)
    page.select_option("#id_status", label="Затворена")
    caption(page, "Накрая поръчката се затваря", 2.5)
    page.click("input[name=_save]")
    page.wait_for_selector("#result_list")
    assert number not in page.inner_text("#result_list")
    caption(page, "Вече я няма в отворените", 2.5)
    page.goto(url + "/admin/orders/closedorder/")
    assert number in page.inner_text("#result_list")
    caption(page, "Тя е в 'Затворени поръчки (история)'", 3.5)
    if full:
        caption(page, "Старите данни се изтриват след срок, който избира фирмата", 4)
        caption(page, "А потопът от спам се ограничава автоматично", 3.5)
        page.goto(url + "/socialni-mrezhi/")
        page.wait_for_selector(".qr")
        assert page.evaluate("document.querySelector('.qr').naturalWidth") > 0
        caption(
            page, "Страницата 'Социални мрежи' с QR кодове - за печат и показване на клиенти", 4.5
        )
    finish(context, page, "staff.webm")


def join_clips(name):
    if not shutil.which("ffmpeg"):
        print("ffmpeg not found: only client.webm and staff.webm were made")
        return None
    mp4 = OUT / name
    graph = (
        "[0:v]scale=-2:800,pad=1280:800:(ow-iw)/2:0:color=white,setsar=1,fps=25[a];"
        "[1:v]scale=1280:800,setsar=1,fps=25[b];[a][b]concat=n=2:v=1:a=0[v]"
    )
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", str(OUT / "client.webm"), "-i",
         str(OUT / "staff.webm"), "-filter_complex", graph, "-map", "[v]", "-c:v", "libx264",
         "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(mp4)],
        check=True,
    )  # fmt: skip
    return mp4


def run_demo(browser, live_server, settings, tmp_path, *, full):
    from django.contrib.auth.models import Group, User

    from orders.models import Order, Service
    from orders.signals import STAFF_GROUP
    from tests.images import scene

    settings.COMPANY_ALERT_EMAIL = ["studio@example.com"]
    mp4_name = "demo-phase-2.mp4" if full else "demo-phase-1.mp4"
    shutil.rmtree(OUT / "raw", ignore_errors=True)  # never OUT itself: the other mp4 stays
    (OUT / mp4_name).unlink(missing_ok=True)
    if full:  # transactional tests lose the seeded services: make our own
        Service.objects.all().delete()
        names = ["Фотосесия", "Обработка на снимки", "Печат на снимки", "Календари"]
        for i, name in enumerate(names):
            Service.objects.create(name=name, description="Кратко описание.", position=i)
    service = Service.objects.filter(is_active=True).first() or Service.objects.create(
        name="Фотосесия"
    )
    staff = User.objects.create_user("studio", password="studio-pass", is_staff=True)
    staff.groups.add(Group.objects.get(name=STAFF_GROUP))
    seed_other_orders(service)
    mail.outbox.clear()
    photos = []
    for i in range(4):
        path = tmp_path / f"foto-{i + 1}.jpg"
        path.write_bytes(scene(i, (900, 600)).read())
        photos.append(str(path))

    client_walkthrough(browser, live_server.url, photos, service.name, full)
    order = Order.objects.get(name="Иван Петров")
    assert order.status == "new" and order.photos.count() == 3
    assert [m.to for m in mail.outbox] == [["ivan.petrov@example.com"], ["studio@example.com"]]
    alert = mail.outbox[1]
    assert alert.reply_to == ["ivan.petrov@example.com"]
    staff_walkthrough(browser, live_server.url, alert.alternatives[0][0], order.number, full)
    order.refresh_from_db()
    assert order.status == "closed" and "снимките са добри" in order.internal_notes

    shutil.rmtree(OUT / "raw", ignore_errors=True)
    mp4 = join_clips(mp4_name)
    assert (OUT / "client.webm").stat().st_size > 0 and (OUT / "staff.webm").stat().st_size > 0
    if mp4:
        assert mp4.stat().st_size > 0


@pytest.mark.django_db(transaction=True)
def test_phase_1_demo(browser, live_server, settings, tmp_path):
    run_demo(browser, live_server, settings, tmp_path, full=False)


@pytest.mark.django_db(transaction=True)
def test_full_demo(browser, live_server, settings, tmp_path):
    run_demo(browser, live_server, settings, tmp_path, full=True)
