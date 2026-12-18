from django.db import migrations


def repair_cart_owner_reference(apps, schema_editor):
    connection = schema_editor.connection
    table_name = "carts"
    quote_name = connection.ops.quote_name

    with connection.cursor() as cursor:
        constraints = connection.introspection.get_constraints(cursor, table_name)
        for name, constraint in constraints.items():
            if (
                constraint.get("columns") == ["owner_id"]
                and constraint.get("foreign_key")
            ):
                cursor.execute(
                    f"ALTER TABLE {quote_name(table_name)} "
                    f"DROP CONSTRAINT {quote_name(name)}"
                )

        cursor.execute(
            """
            UPDATE carts AS cart
            SET owner_id = patient.id
            FROM patients AS patient
            WHERE patient.patient_id = cart.owner_id
            """
        )
        cursor.execute(
            """
            SELECT COUNT(*)
            FROM carts AS cart
            LEFT JOIN patients AS patient ON patient.id = cart.owner_id
            WHERE patient.id IS NULL
            """
        )
        orphaned_cart_count = cursor.fetchone()[0]
        if orphaned_cart_count:
            raise RuntimeError(
                f"Cannot repair {orphaned_cart_count} cart owner reference(s): "
                "they do not match a patient profile. Resolve these references "
                "before applying this migration."
            )

        cursor.execute(
            f"""
            ALTER TABLE {quote_name(table_name)}
            ADD CONSTRAINT {quote_name("carts_owner_id_fk")}
            FOREIGN KEY (owner_id)
            REFERENCES {quote_name("patients")} (id)
            ON DELETE CASCADE
            DEFERRABLE INITIALLY DEFERRED
            """
        )


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0005_patientprofile_height_cm_patientprofile_weight_kg"),
        ("medistore", "0002_alter_cart_id_alter_cartitem_id_alter_category_id_and_more"),
    ]

    operations = [
        migrations.RunPython(
            repair_cart_owner_reference,
            reverse_code=migrations.RunPython.noop,
        ),
    ]
