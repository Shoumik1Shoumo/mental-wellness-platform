import logging
from django.core.management.base import BaseCommand
from django.db import transaction
from home.models import BlogPost

logger = logging.getLogger(__name__)

class Command(BaseCommand):
    help = 'Safely updates the content of the three new blog posts with full articles'

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Run the script without actually modifying the database',
        )

    def handle(self, *args, **options):
        dry_run = options['dry_run']
        
        updates = [
            {
                'slug': 'understanding-depression-symptoms',
                'expected_placeholder': 'A detailed look at depression symptoms.',
                'new_content': """
Depression is a common but serious mental health condition that affects how you feel, think, and handle daily activities. It goes beyond normal feelings of sadness or temporary mood fluctuations, often persisting for weeks or months and significantly impacting various areas of life. Understanding its symptoms is a crucial first step toward finding appropriate support.

**1. Emotional Symptoms**
The core emotional symptoms of depression often include a persistent feeling of sadness, emptiness, or hopelessness. Individuals may experience an overall flattening of emotions, finding it difficult to experience joy even in situations they previously enjoyed. Unexplained crying spells and a general sense of despair are also common emotional indicators.

**2. Loss of Interest (Anhedonia)**
A hallmark of depression is a marked decrease in interest or pleasure in all, or almost all, daily activities. Hobbies, social engagements, and relationships that once brought satisfaction may feel meaningless or exhausting. This withdrawal is not necessarily a choice but a profound symptom of the condition.

**3. Energy and Motivation**
Depression frequently causes a significant depletion of energy. Even small tasks, such as getting out of bed or taking a shower, can feel overwhelmingly difficult. This profound fatigue often leads to a severe lack of motivation, making it hard to initiate or complete everyday responsibilities.

**4. Sleep Changes**
Sleep disturbances are highly prevalent. This can manifest as insomnia (difficulty falling asleep, staying asleep, or waking up unusually early) or hypersomnia (sleeping excessively). These sleep disruptions often worsen other symptoms, creating a challenging cycle of exhaustion and emotional vulnerability.

**5. Appetite Changes**
Significant changes in appetite and weight can occur without conscious effort. Some individuals may lose their appetite completely, leading to unintended weight loss, while others may experience increased cravings, often for carbohydrate-rich comfort foods, resulting in weight gain.

**6. Concentration Problems**
Depression can severely impair cognitive function. Individuals often report difficulty concentrating, focusing on tasks, or making decisions. Memory problems, particularly short-term memory and recall, can also become noticeably worse, affecting work or academic performance.

**7. Feelings of Guilt and Worthlessness**
A pervasive sense of worthlessness or excessive, inappropriate guilt is common. Individuals may disproportionately blame themselves for past mistakes, perceive themselves as a burden to others, or maintain an unrealistically negative view of their own value and capabilities.

**8. Effect on Daily Life**
Collectively, these symptoms can severely disrupt daily functioning. Maintaining employment, managing household chores, and sustaining relationships become arduous tasks. The cumulative effect can lead to social isolation and a diminished quality of life.

**9. Practical Self-Support**
While navigating depression, gentle self-care is essential. Focus on establishing small, manageable routines. Prioritize basic needs like hydration and nutrition. Break larger tasks into tiny, achievable steps, and try to incorporate small amounts of physical activity, even just a short walk, into your day.

**10. When to Seek Professional Support**
If you experience several of these symptoms consistently for more than two weeks, and they interfere with your daily life, it is advisable to seek professional support. A mental health professional, such as a therapist or psychiatrist, can provide a comprehensive assessment and discuss evidence-based treatment options tailored to your needs.

Remember, experiencing these symptoms is not a personal failure, and reaching out for help is a sign of strength and a positive step toward recovery.
                """
            },
            {
                'slug': 'cognitive-behavioral-therapy-explained',
                'expected_placeholder': 'An overview of Cognitive Behavioral Therapy (CBT).',
                'new_content': """
Cognitive Behavioral Therapy (CBT) is a widely recognized, evidence-based psychological treatment that has proven effective for a range of mental health challenges, including depression, anxiety disorders, and stress. It is a structured, practical approach that focuses on the present, aiming to identify and change unhelpful patterns of thinking and behavior.

**1. What CBT Is**
At its core, CBT is a collaborative and goal-oriented form of talk therapy. It differs from some traditional therapies by focusing less on diagnosing the past and more on equipping individuals with practical strategies to manage current problems. It empowers the individual to become their own therapist over time.

**2. Thoughts, Feelings, and Behavior**
The fundamental premise of CBT is the interconnectedness of our thoughts, feelings, and behaviors. It suggests that it is not necessarily events themselves that upset us, but rather the meanings we attach to them. A negative thought can lead to negative emotions, which in turn can drive unhelpful behaviors, creating a self-perpetuating cycle.

**3. Unhelpful Thought Patterns**
CBT helps individuals recognize "cognitive distortions" – systematic biases in how we think. These might include "catastrophizing" (expecting the worst possible outcome), "black-and-white thinking" (seeing things in extremes), or "overgeneralization" (drawing broad negative conclusions from a single event). Identifying these patterns is the first step toward change.

**4. Cognitive Restructuring**
Once unhelpful thoughts are identified, CBT utilizes cognitive restructuring. This involves challenging the accuracy and usefulness of these thoughts. Patients learn to treat their thoughts as hypotheses rather than facts, examining the evidence for and against them, and gradually developing more balanced and realistic perspectives.

**5. Behavioral Techniques**
In addition to cognitive strategies, CBT incorporates behavioral techniques. This might involve "behavioral activation" – scheduling activities that bring a sense of achievement or pleasure to counteract the withdrawal often seen in depression. It can also include graded exposure to feared situations to reduce anxiety.

**6. What a CBT Session May Involve**
A typical CBT session is structured and collaborative. The therapist and client often set an agenda together. Sessions involve discussing current challenges, reviewing homework from the previous week, learning new skills or concepts, and planning practice for the upcoming week. It is a very active form of therapy.

**7. Practice Between Sessions**
A critical component of CBT is the practice that occurs outside of the therapy room. Often referred to as "homework," this might involve keeping thought records, practicing new behavioral responses, or reading educational materials. This consistent practice is essential for translating insights into lasting changes in daily life.

**8. Benefits and Limitations**
CBT offers numerous benefits, including being relatively short-term, highly structured, and focused on practical skill-building. However, it requires active participation and commitment. While highly effective for many, it is not a cure-all and does not guarantee recovery; it provides tools to better manage psychological distress.

**9. When Professional Support is Appropriate**
If you find that negative thought patterns are significantly impacting your mood, relationships, or ability to function, seeking professional support to learn CBT techniques can be very beneficial. A trained therapist can guide you safely through the process of challenging deeply ingrained beliefs.

CBT offers a practical, structured framework for understanding and improving mental well-being by addressing the crucial link between how we think and how we feel.
                """
            },
            {
                'slug': 'workplace-wellness-preventing-burnout',
                'expected_placeholder': 'How to maintain wellness and prevent burnout in the modern workplace.',
                'new_content': """
In today's fast-paced professional environment, the line between healthy productivity and chronic stress can easily blur. Workplace wellness is no longer just a trend, but a critical necessity for sustaining both personal health and career longevity. A key component of this wellness is actively preventing burnout.

**1. What Burnout Is**
Burnout is not simply feeling tired after a long day; it is a state of chronic physical and emotional exhaustion. It is often accompanied by feelings of cynicism, detachment from work, and a sense of reduced professional efficacy. It occurs when the demands of a job consistently outweigh the resources available to cope with them.

**2. Common Signs of Burnout**
Recognizing the early signs is vital. Common indicators include persistent fatigue that isn't relieved by rest, increased irritability with colleagues, a growing sense of dread about the workday, and difficulty concentrating on tasks. You might also notice physical symptoms like headaches or changes in sleep patterns.

**3. Emotional Exhaustion**
At the heart of burnout is profound emotional exhaustion. This feels like having your inner resources completely depleted. You may feel drained, overwhelmed, and unable to meet the emotional demands of your job or interact effectively with others, leading to a sense of emotional numbness.

**4. Reduced Motivation**
As burnout progresses, a significant drop in motivation often occurs. Projects that once sparked interest may now feel like insurmountable burdens. This lack of drive can manifest as procrastination, missing deadlines, or a general feeling that your efforts are pointless or unappreciated.

**5. Work-Life Boundaries**
Establishing clear boundaries between professional and personal life is essential for prevention. This means actively disconnecting from work communications after hours, resisting the urge to constantly check emails, and ensuring that your personal time is truly your own. Clear boundaries protect your recovery time.

**6. Taking Breaks**
Consistent, short breaks during the workday are crucial for maintaining focus and energy. Step away from your desk, stretch, or take a brief walk. These micro-breaks prevent cognitive fatigue and help reset your mental state, making you more effective when you return to your tasks.

**7. Workload Management**
Unmanageable workloads are a primary driver of burnout. It's important to develop realistic expectations and prioritize tasks effectively. This may involve delegating responsibilities, communicating with supervisors about capacity limits, and learning to respectfully say 'no' to non-essential demands.

**8. Sleep and Recovery**
Quality sleep forms the foundation of physical and mental resilience. Prioritize a consistent sleep schedule and create a relaxing bedtime routine to ensure adequate rest. Recovery also includes engaging in activities outside of work that replenish your energy and bring you joy.

**9. Communication at Work**
Open and honest communication in the workplace can mitigate stress. Discussing challenges with supportive colleagues or raising concerns about workload with management can foster a more supportive environment. Feeling heard and understood can significantly reduce feelings of isolation and pressure.

**10. Healthy Workplace Habits**
Cultivating healthy daily habits contributes to overall wellness. This includes maintaining a nutritious diet to stabilize energy levels, staying hydrated, and incorporating physical movement into your day, whether through exercise or simply choosing to walk or stand more often.

**11. When Professional Support May Help**
If you recognize severe signs of burnout that persist despite your efforts to manage stress, seeking professional support is a wise step. A counselor or therapist can provide valuable tools for coping with workplace stress, improving emotional regulation, and re-evaluating career boundaries.

Prioritizing workplace wellness is an ongoing practice of self-awareness and proactive management, essential for long-term health and professional fulfillment.
                """
            }
        ]

        try:
            with transaction.atomic():
                for update_data in updates:
                    slug = update_data['slug']
                    expected_placeholder = update_data['expected_placeholder']
                    new_content = update_data['new_content'].strip()

                    try:
                        blog = BlogPost.objects.get(slug=slug)
                    except BlogPost.DoesNotExist:
                        self.stdout.write(self.style.WARNING(f"Blog with slug '{slug}' not found. Skipping."))
                        continue

                    current_content = blog.content.strip()
                    
                    self.stdout.write(f"Inspecting '{blog.title}':")
                    self.stdout.write(f"  Current length: {len(current_content)} chars")
                    
                    if current_content == expected_placeholder.strip():
                        self.stdout.write(self.style.SUCCESS("  Placeholder matches exactly. Ready to update."))
                        if not dry_run:
                            blog.content = new_content
                            blog.save()
                            self.stdout.write(self.style.SUCCESS(f"  Updated '{blog.title}'. New word count: {len(new_content.split())}. New read time: {blog.read_time} min."))
                        else:
                            self.stdout.write(self.style.WARNING(f"  DRY RUN: Would update '{blog.title}' to {len(new_content.split())} words."))
                    else:
                        self.stdout.write(self.style.ERROR(f"  Placeholder MISMATCH for '{blog.title}'. Content has likely been modified. Skipping."))
                        self.stdout.write(f"  Expected: '{expected_placeholder.strip()}'")
                        self.stdout.write(f"  Actual: '{current_content[:100]}...'")

                if dry_run:
                    self.stdout.write(self.style.WARNING("Dry run completed. No changes were made to the database."))
                else:
                    self.stdout.write(self.style.SUCCESS("Database updates completed successfully."))
        
        except Exception as e:
            self.stdout.write(self.style.ERROR(f"An error occurred during the update: {str(e)}"))
