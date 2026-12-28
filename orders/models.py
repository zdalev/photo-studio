import uuid
from pathlib import Path

from django.db import models
from django.utils import timezone


class Service(models.Model):
    name = models.CharField("Име", max_length=100)
    description = models.TextField("Описание", blank=True)
    is_active = models.BooleanField("Активна", default=True)
    position = models.PositiveIntegerField("Позиция", default=0)

    class Meta:
        ordering = ["position", "name"]
        verbose_name = "Услуга"
        verbose_name_plural = "Услуги"

    def __str__(self):
        return self.name


class Order(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Чернова"
        NEW = "new", "Нова"
        IN_PROGRESS = "in_progress", "В работа"
        READY = "ready", "Готова"
        CLOSED = "closed", "Затворена"

    OPEN_STATUSES = (Status.NEW, Status.IN_PROGRESS, Status.READY)

    status = models.CharField(
        "Статус", max_length=20, choices=Status.choices, default=Status.DRAFT, db_index=True
    )
    # shortcut: null (not blank) so many drafts can share "no number" under unique
    number = models.CharField("Номер", max_length=20, unique=True, null=True, blank=True)
    name = models.CharField("Име", max_length=100)
    email = models.EmailField("Имейл")
    phone = models.CharField("Телефон", max_length=20)
    service = models.ForeignKey(
        Service,
        verbose_name="Услуга",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="orders",
    )
    description = models.TextField("Описание", blank=True)
    privacy_accepted_at = models.DateTimeField("Съгласие с поверителността", null=True, blank=True)
    created_at = models.DateTimeField("Създадена", auto_now_add=True)
    submitted_at = models.DateTimeField("Изпратена", null=True, blank=True)
    closed_at = models.DateTimeField("Затворена на", null=True, blank=True)
    internal_notes = models.TextField("Вътрешни бележки", blank=True)
    confirmation_sent = models.BooleanField("Потвърждението е изпратено", default=False)
    alert_sent = models.BooleanField("Известието е изпратено", default=False)

    class Meta:
        ordering = ["-id"]
        verbose_name = "Поръчка"
        verbose_name_plural = "Поръчки"

    def __str__(self):
        return self.number or f"Чернова #{self.pk}"

    def submit(self):
        now = timezone.now()
        self.status = self.Status.NEW
        self.submitted_at = now
        self.number = f"{timezone.localtime(now).year}-{self.pk:05d}"
        self.save(update_fields=["status", "submitted_at", "number"])

    def close(self):
        self.status = self.Status.CLOSED
        self.closed_at = timezone.now()
        self.save(update_fields=["status", "closed_at"])

    def reopen(self):
        self.status = self.Status.IN_PROGRESS
        self.closed_at = None
        self.save(update_fields=["status", "closed_at"])


class OpenOrder(Order):
    class Meta:
        proxy = True
        verbose_name = "Отворена поръчка"
        verbose_name_plural = "Отворени поръчки"


class ClosedOrder(Order):
    class Meta:
        proxy = True
        verbose_name = "Затворена поръчка"
        verbose_name_plural = "Затворени поръчки (история)"


def photo_path(instance, filename):
    # Random name: the customer's file name is never used on disk.
    ext = Path(filename).suffix.lower()
    if not (ext[1:].isalnum() and len(ext) <= 6):
        ext = ""
    return f"orders/{instance.order_id}/{uuid.uuid4().hex}{ext}"


class Photo(models.Model):
    order = models.ForeignKey(
        Order, verbose_name="Поръчка", on_delete=models.CASCADE, related_name="photos"
    )
    file = models.FileField("Файл", upload_to=photo_path, max_length=200)
    original_name = models.CharField("Оригинално име", max_length=255)
    size = models.PositiveBigIntegerField("Размер (байтове)")
    uploaded_at = models.DateTimeField("Качена", auto_now_add=True)

    class Meta:
        ordering = ["id"]
        verbose_name = "Снимка"
        verbose_name_plural = "Снимки"

    def __str__(self):
        return self.original_name

    @property
    def thumbnail_name(self):
        """Storage name of the cached thumbnail (created in a later batch)."""
        return f"thumbs/{self.pk}.jpg"
