from django.core.management.base import BaseCommand

from ai_coach.capabilities.roadmap.catalog_seed import seed_catalog


class Command(BaseCommand):
    help = "Seed the learning-resource catalog that roadmaps link to."

    def handle(self, *args, **options):
        self.stdout.write(f"catalog: {seed_catalog()} resources")
