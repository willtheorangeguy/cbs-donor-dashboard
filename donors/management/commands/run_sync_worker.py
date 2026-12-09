import asyncio
import logging

from django.core.management.base import BaseCommand

from donors.worker import Worker


class Command(BaseCommand):
    help = "Run the scheduled CBS sync and private browser bridge."

    def handle(self, *args, **options):
        logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
        asyncio.run(Worker().run())
