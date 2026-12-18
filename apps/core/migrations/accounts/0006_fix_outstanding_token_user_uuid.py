from django.db import migrations


def repair_outstanding_token_user_ids(apps, schema_editor):
    connection = schema_editor.connection
    table_name = "token_blacklist_outstandingtoken"
    quote_name = connection.ops.quote_name

    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT data_type
            FROM information_schema.columns
            WHERE table_schema = current_schema()
              AND table_name = %s
              AND column_name = %s
            """,
            [table_name, "user_id"],
        )
        result = cursor.fetchone()
        if result is None:
            raise RuntimeError(f"Missing {table_name}.user_id column")

        if result[0] != "uuid":
            constraints = connection.introspection.get_constraints(cursor, table_name)
            for name, constraint in constraints.items():
                if (
                    constraint.get("columns") == ["user_id"]
                    and constraint.get("foreign_key")
                ):
                    cursor.execute(
                        f"ALTER TABLE {quote_name(table_name)} "
                        f"DROP CONSTRAINT {quote_name(name)}"
                    )

            cursor.execute(
                f"ALTER TABLE {quote_name(table_name)} "
                "ALTER COLUMN user_id DROP NOT NULL"
            )
            cursor.execute(
                f"ALTER TABLE {quote_name(table_name)} "
                "ALTER COLUMN user_id TYPE uuid "
                "USING md5('accounts.user:' || user_id::text)::uuid"
            )

        cursor.execute(
            f"""
            UPDATE {quote_name(table_name)} AS outstanding
            SET user_id = NULL
            WHERE user_id IS NOT NULL
              AND NOT EXISTS (
                  SELECT 1
                  FROM {quote_name("users")} AS user_record
                  WHERE user_record.id = outstanding.user_id
              )
            """
        )

        constraints = connection.introspection.get_constraints(cursor, table_name)
        has_user_foreign_key = any(
            constraint.get("columns") == ["user_id"]
            and constraint.get("foreign_key")
            and constraint["foreign_key"][0] == "users"
            for constraint in constraints.values()
        )
        if not has_user_foreign_key:
            cursor.execute(
                f"""
                ALTER TABLE {quote_name(table_name)}
                ADD CONSTRAINT {quote_name(table_name + "_user_id_user_fk")}
                FOREIGN KEY (user_id)
                REFERENCES {quote_name("users")} (id)
                ON DELETE SET NULL
                DEFERRABLE INITIALLY DEFERRED
                """
            )


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0005_patientprofile_height_cm_patientprofile_weight_kg"),
        ("token_blacklist", "0013_alter_blacklistedtoken_options_and_more"),
    ]

    operations = [
        migrations.RunPython(
            repair_outstanding_token_user_ids,
            reverse_code=migrations.RunPython.noop,
        ),
    ]
