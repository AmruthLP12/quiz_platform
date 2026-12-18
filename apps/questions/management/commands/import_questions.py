import json

from django.core.management.base import BaseCommand, CommandError

from apps.questions.services import ImportValidationError, import_questions


class Command(BaseCommand):
    help = "Import courses, topics and questions from a JSON file."

    def add_arguments(self, parser):
        parser.add_argument("file")
        parser.add_argument("--publish", action="store_true", help="Publish new items (default: leave unpublished).")
        parser.add_argument(
            "--update", action="store_true",
            help="Refresh explanation, use case, code, interview and difficulty of questions that already exist.",
        )

    def handle(self, file, publish, update, **options):
        try:
            with open(file, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, json.JSONDecodeError) as e:
            raise CommandError(f"Cannot read {file}: {e}")
        try:
            result = import_questions(data, publish=publish, update_notes=update)
        except ImportValidationError as e:
            raise CommandError("Nothing imported:\n  " + "\n  ".join(e.errors))
        self.stdout.write(self.style.SUCCESS(f"Added {result['added']}, updated {result['updated']}, skipped {result['skipped']} existing."))
