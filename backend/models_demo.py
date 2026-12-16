"""Inspect registered PostgreSQL ORM metadata without connecting to a database."""

import sys

from sqlalchemy import inspect
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateIndex, CreateTable
from sqlalchemy.orm import configure_mappers

from app.core.config import get_database_settings
from app.db.base import Base
from app.models import (
    Analysis,
    InterviewAnswer,
    InterviewQuestion,
    InterviewSession,
    Recommendation,
    Resume,
    SkillReview,
    User,
    UserSession,
)


MODELS = (
    User,
    UserSession,
    Resume,
    Analysis,
    Recommendation,
    InterviewSession,
    InterviewQuestion,
    InterviewAnswer,
    SkillReview,
)


def main() -> int:
    """Print model metadata and compile PostgreSQL DDL without executing it."""
    try:
        configured_schema = get_database_settings().db_schema
        configure_mappers()
        dialect = postgresql.dialect()
        inspector = inspect

        tables = Base.metadata.sorted_tables
        if len(tables) != len(MODELS):
            raise RuntimeError("The registered table count does not match the model count.")
        if any(table.schema is not None for table in tables):
            raise RuntimeError("Application table metadata must remain schema-neutral.")

        compiled_statements = []
        relationship_count = 0
        index_count = 0
        print(f"Application schema: {configured_schema}")
        print(f"Registered table count: {len(tables)}")
        print(
            "Metadata strategy: schema-neutral; configured search_path/schema map "
            "applies the schema"
        )

        for model in MODELS:
            mapper = inspector(model)
            relationships = mapper.relationships
            relationship_count += len(relationships)
            table = model.__table__
            index_count += len(table.indexes)
            print(
                f"\n{table.name}: columns={len(table.columns)}, "
                f"primary_key={', '.join(column.name for column in table.primary_key)}, "
                f"foreign_keys={len(table.foreign_keys)}, "
                f"relationships={len(relationships)}, indexes={len(table.indexes)}"
            )
            compiled_statements.append(str(CreateTable(table).compile(dialect=dialect)))
            compiled_statements.extend(
                str(CreateIndex(index).compile(dialect=dialect))
                for index in sorted(table.indexes, key=lambda item: item.name or "")
            )

        if any("public." in statement for statement in compiled_statements):
            raise RuntimeError("Compiled application DDL unexpectedly targets public.")

        print(f"Total ORM relationships: {relationship_count}")
        print(f"Total secondary indexes: {index_count}")
        print("Mapper configuration: passed")
        print(
            "PostgreSQL table/index DDL compilation: passed "
            f"({len(compiled_statements)} statements)"
        )
        print("No database connection or schema changes were performed.")
        print("Model metadata inspection: SUCCESS")
        return 0
    except Exception as error:
        # Do not print exception details that might contain configuration data.
        print(
            f"Model metadata inspection: FAILED ({type(error).__name__}). "
            "Check the model definitions and database settings.",
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
