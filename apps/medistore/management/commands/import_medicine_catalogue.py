import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from apps.core.constants.default_values import DosageForm
from apps.medistore.models import Medicine, MedicineAlias


class Command(BaseCommand):
    help = "Import a legally obtained medicine catalogue or aliases from JSON."

    def add_arguments(self, parser):
        parser.add_argument("file", type=str)
        parser.add_argument("--source", default="")

    def handle(self, *args, **options):
        path = Path(options["file"])
        if not path.is_file():
            raise CommandError("Catalogue file does not exist.")
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:
            raise CommandError(f"Invalid JSON catalogue: {exc}") from exc
        if not isinstance(data, list):
            raise CommandError("Catalogue JSON must be a list.")

        created = 0
        aliases = 0
        for row in data:
            sku = str(row.get("sku") or "").strip()
            name = str(row.get("name") or "").strip()
            if not sku or not name:
                continue
            medicine, was_created = Medicine.objects.update_or_create(
                SKU=sku,
                defaults={
                    "name": name,
                    "cost_price": row.get("cost_price") or 0,
                    "retail_price": row.get("retail_price") or 0,
                    "dosage_strength": str(row.get("strength") or ""),
                    "dosage_form": row.get("dosage_form") or DosageForm.TABLET.value,
                    "salt_composition": row.get("generic_name") or "",
                    "manufacturer": row.get("manufacturer") or "",
                    "is_generic": bool(row.get("is_generic", False)),
                },
            )
            created += int(was_created)
            for alias in row.get("aliases") or []:
                _, was_alias_created = MedicineAlias.objects.get_or_create(
                    medicine=medicine,
                    alias=str(alias).strip(),
                    country=str(row.get("country") or "").strip(),
                    defaults={"source": options["source"]},
                )
                aliases += int(was_alias_created)
        self.stdout.write(self.style.SUCCESS(
            f"Catalogue import complete: {created} medicines created, {aliases} aliases created."
        ))
