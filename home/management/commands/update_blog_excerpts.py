from django.core.management.base import BaseCommand
from django.db import transaction
from home.models import BlogPost

class Command(BaseCommand):
    help = 'Updates missing excerpts for specific student blogs without modifying existing blogs'

    def handle(self, *args, **options):
        # Excerpt map based on the seeded student blogs
        excerpt_map = {
            "exam-stress-how-to-stay-calm-and-focused-under-pressure": "Discover practical strategies to manage exam stress, create a realistic study schedule, and maintain focus under pressure for better academic performance.",
            "overthinking-at-night-why-students-struggle-to-switch-off": "Explore why students struggle with overthinking at night and learn effective routines to calm your racing mind for a better night's sleep.",
            "academic-burnout-signs-students-should-not-ignore": "Learn how to recognize the early signs of academic burnout and discover practical self-care strategies to regain your energy and motivation.",
            "fear-of-failure-coping-with-academic-and-career-pressure": "Understand the root causes of the fear of failure and learn how to reframe setbacks to cope with academic and career pressures effectively.",
            "social-media-and-mental-health-finding-a-healthy-balance": "Explore the impact of social media on mental health and discover actionable ways to find a healthy digital balance in your daily life.",
            "comparing-yourself-with-others-protecting-your-self-esteem": "Learn how to protect your self-esteem by recognizing the illusion of comparison and focusing on your own unique journey of personal growth.",
            "creating-meaningful-connections-during-university-life": "Discover practical tips for building a strong support network and creating genuine, meaningful connections during your university years.",
            "why-students-struggle-with-sleep-and-how-it-affects-mental-health": "Understand the vital connection between sleep and mental health, and learn how to establish a consistent routine for better rest and focus.",
            "procrastination-stress-and-the-student-mind": "Explore the psychological link between procrastination and stress, and discover effective techniques to overcome avoidance and build momentum.",
            "simple-mindfulness-techniques-for-busy-students-and-young-adults": "Discover simple, accessible mindfulness techniques that busy students can integrate into their daily routines to reduce stress and improve focus.",
        }

        updated_count = 0
        skipped_count = 0

        with transaction.atomic():
            # Get all blogs
            all_blogs = BlogPost.objects.all()
            
            for blog in all_blogs:
                if blog.slug in excerpt_map and (not blog.excerpt or blog.excerpt.strip() == ""):
                    blog.excerpt = excerpt_map[blog.slug]
                    blog.save(update_fields=['excerpt'])
                    updated_count += 1
                    self.stdout.write(self.style.SUCCESS(f"Updated excerpt for: {blog.title}"))
                else:
                    skipped_count += 1

        self.stdout.write(self.style.SUCCESS(f"\nSuccessfully updated {updated_count} missing blog excerpts."))
        self.stdout.write(self.style.WARNING(f"Skipped {skipped_count} blogs with missing excerpts (not in our seed list)."))
