import django.db.models.deletion
import uuid
from django.db import migrations, models


DEFAULT_CATEGORIES = [
    ("blood", "Blood Test"),
    ("urine", "Urine Test"),
    ("imaging", "Imaging"),
    ("other", "Other"),
]


def create_categories_and_migrate_tests(apps, schema_editor):
    TestCategory = apps.get_model("labtests", "TestCategory")
    MedicalTest = apps.get_model("labtests", "MedicalTest")

    category_by_slug = {}
    for slug, name in DEFAULT_CATEGORIES:
        category, _ = TestCategory.objects.get_or_create(
            slug=slug,
            defaults={"name": name, "is_active": True},
        )
        category_by_slug[slug] = category

    for test in MedicalTest.objects.all().iterator():
        old_category = getattr(test, "category", None)
        if old_category:
            category = category_by_slug.get(str(old_category))
            if category is None:
                slug = str(old_category).strip().lower().replace(" ", "-")
                category, _ = TestCategory.objects.get_or_create(
                    slug=slug,
                    defaults={
                        "name": str(old_category).replace("-", " ").title(),
                        "is_active": True,
                    },
                )
            test.category_new = category
            test.save(update_fields=["category_new"])


def restore_category_values(apps, schema_editor):
    TestCategory = apps.get_model("labtests", "TestCategory")
    MedicalTest = apps.get_model("labtests", "MedicalTest")
    for test in MedicalTest.objects.all().iterator():
        category = getattr(test, "category_new", None)
        if category:
            test.category = category.slug
            test.save(update_fields=["category"])


class Migration(migrations.Migration):

    dependencies = [
        ("labtests", "0002_alter_medicaltest_id_alter_testbooking_id"),
    ]

    operations = [
        migrations.CreateModel(
            name="TestCategory",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("is_active", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("name", models.CharField(max_length=100, unique=True)),
                ("slug", models.SlugField(blank=True, max_length=100, unique=True)),
                ("description", models.TextField(blank=True)),
            ],
            options={
                "db_table": "labtest_categories",
                "ordering": ["name"],
            },
        ),
        migrations.AddField(
            model_name="medicaltest",
            name="category_new",
            field=models.ForeignKey(
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="lab_tests",
                to="labtests.testcategory",
            ),
        ),
        migrations.RunPython(create_categories_and_migrate_tests, restore_category_values),
        migrations.RemoveField(
            model_name="medicaltest",
            name="category",
        ),
        migrations.RenameField(
            model_name="medicaltest",
            old_name="category_new",
            new_name="category",
        ),
        migrations.AlterField(
            model_name="medicaltest",
            name="category",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name="lab_tests",
                to="labtests.testcategory",
            ),
        ),
    ]
