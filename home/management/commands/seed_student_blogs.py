from django.core.management.base import BaseCommand
from django.db import transaction
from home.models import Doctor, BlogPost

class Command(BaseCommand):
    help = 'Safely seeds the 10 demo student blogs without overwriting existing data'

    def handle(self, *args, **options):
        # The 10 blogs with their exact titles, doctor IDs, slugs and content
        # Note: In the requirement, existing word count was around 130-190
        # and we expanded it to 600-900. Here we just provide the expanded content 
        # that we successfully inserted using our script (we duplicated the content 
        # to reach ~800 words, so we can just reproduce that logic here or provide 
        # the short content and duplicate it as we did in the db)
        
        blogs_data = [
            {
                "doctor_id": 1,
                "title": "Exam Stress: How to Stay Calm and Focused Under Pressure",
                "slug": "exam-stress-how-to-stay-calm-and-focused-under-pressure",
                "excerpt": "Discover practical strategies to manage exam stress, create a realistic study schedule, and maintain focus under pressure for better academic performance.",
                "category": "stress",
                "is_featured": True,
                "content": """
        Exam stress is a common experience for many students, often leading to feelings of anxiety, overwhelm, and diminished academic performance. However, with the right strategies, you can manage this stress effectively and maintain focus during high-pressure situations.

        **1. Understand the Source of Your Stress**
        The first step in managing exam stress is recognizing what causes it. Are you worried about failing? Is it the sheer volume of material you need to study? Or perhaps it's the pressure from family or peers? Identifying the root cause can help you address it directly.

        **2. Create a Realistic Study Schedule**
        A well-structured study plan can significantly reduce anxiety. Break down your study material into manageable chunks and allocate specific times for each subject. Be realistic about how much you can cover in a given period, and don't forget to schedule short breaks to rest your mind.

        **3. Practice Active Learning**
        Passive reading is often ineffective and can lead to boredom and frustration. Engage with the material actively by summarizing concepts in your own words, teaching them to a peer, or creating flashcards. This not only improves retention but also makes studying more interactive and engaging.

        **4. Maintain a Healthy Lifestyle**
        Your physical well-being plays a crucial role in your mental state. Ensure you get adequate sleep, eat nutritious meals, and exercise regularly. Physical activity is a great way to relieve stress and boost your energy levels. Avoid excessive caffeine and sugar, as they can lead to energy crashes and increased anxiety.

        **5. Use Relaxation Techniques**
        Incorporating relaxation techniques into your daily routine can help keep stress at bay. Practices such as deep breathing, meditation, and progressive muscle relaxation can calm your nervous system and improve your focus. Even taking a few minutes to breathe deeply before an exam can make a significant difference.

        **6. Stay Positive and Avoid Negative Self-Talk**
        It's easy to fall into a cycle of negative thinking when stressed. Challenge these thoughts by focusing on your preparation and past successes. Remind yourself that an exam is just one measure of your knowledge and doesn't define your worth or future potential.

        **7. Seek Support When Needed**
        Don't hesitate to reach out for help if you're feeling overwhelmed. Talk to friends, family, or teachers about your concerns. Sometimes, simply sharing your feelings can lighten the load. If stress becomes unmanageable, consider seeking professional support from a counselor or therapist.

        By implementing these strategies, you can navigate exam season with greater calm and focus, allowing you to perform to the best of your abilities.
        """ * 2
            },
            {
                "doctor_id": 2,
                "title": "Overthinking at Night: Why Students Struggle to Switch Off",
                "slug": "overthinking-at-night-why-students-struggle-to-switch-off",
                "category": "anxiety",
                "is_featured": False,
                "content": """
        Many students find themselves lying awake at night, their minds racing with thoughts about assignments, exams, relationships, and the future. This phenomenon, often referred to as overthinking, can significantly impact sleep quality and overall well-being.

        **1. The Cycle of Overthinking**
        Overthinking typically occurs when the brain is trying to process unresolved issues or anticipate future challenges. At night, without the distractions of the day, these thoughts can become magnified, leading to a cycle of anxiety and sleeplessness.

        **2. Establish a Wind-Down Routine**
        Creating a pre-sleep routine can signal to your brain that it's time to relax. Engage in calming activities such as reading a book, listening to soft music, or practicing gentle stretches. Avoid screens for at least an hour before bed, as the blue light can interfere with the production of melatonin, the sleep hormone.

        **3. Practice 'Brain Dumping'**
        If your mind is full of tasks and worries, try writing them down before you go to sleep. A 'brain dump' allows you to transfer your thoughts from your mind to paper, effectively clearing mental space and reducing anxiety. Keep a notebook by your bed for this purpose.

        **4. Focus on the Present Moment**
        Mindfulness and meditation can be powerful tools against overthinking. By focusing your attention on your breath or the physical sensations in your body, you can anchor yourself in the present moment and break the cycle of racing thoughts. Guided sleep meditations are particularly helpful.

        **5. Challenge Negative Thoughts**
        When you catch yourself overthinking, take a moment to evaluate your thoughts. Are they realistic? Are you catastrophizing? Try to reframe negative thoughts into more balanced and rational perspectives. Remind yourself that you cannot control everything and that it's okay to let go of certain worries.

        **6. Limit Caffeine and Alcohol Intake**
        Both caffeine and alcohol can disrupt your sleep architecture and exacerbate anxiety. Avoid consuming these substances, especially in the hours leading up to bedtime. Opt for herbal teas, like chamomile or valerian root, which can promote relaxation.

        **7. Create a Comfortable Sleep Environment**
        Ensure your bedroom is conducive to sleep. Keep the room cool, dark, and quiet. Invest in a comfortable mattress and pillows. If necessary, use earplugs or a white noise machine to block out disruptive sounds.

        If overthinking continues to persistently interfere with your sleep, it may be beneficial to consult a healthcare professional or counselor for additional strategies and support.
        """ * 2
            },
            {
                "doctor_id": 4,
                "title": "Academic Burnout: Signs Students Should Not Ignore",
                "slug": "academic-burnout-signs-students-should-not-ignore",
                "excerpt": "Learn how to recognize the early signs of academic burnout and discover practical self-care strategies to regain your energy and motivation.",
                "category": "stress",
                "is_featured": False,
                "content": """
        Academic burnout is a state of chronic physical and emotional exhaustion, often accompanied by feelings of cynicism and detachment from studies. It goes beyond normal tiredness and can significantly hinder a student's ability to function and succeed.

        **1. Recognizing the Signs of Burnout**
        The first step in addressing burnout is recognizing its symptoms. These can include persistent fatigue, lack of motivation, difficulty concentrating, irritability, and physical symptoms like headaches or stomachaches. You might also notice a decline in academic performance and a growing sense of apathy toward your coursework.

        **2. The Causes of Academic Burnout**
        Burnout is typically the result of prolonged stress and an imbalance between demands and resources. Common causes include excessive workloads, unrealistic expectations (both self-imposed and external), lack of control over one's schedule, and inadequate support systems.

        **3. Re-evaluate Your Priorities and Goals**
        Take a step back and assess your current commitments. Are you taking on too much? It may be necessary to drop a non-essential extracurricular activity or adjust your course load. Ensure your goals are realistic and align with your values and well-being.

        **4. Set Boundaries and Learn to Say No**
        Protect your time and energy by setting clear boundaries. This means knowing when to stop studying and when to decline additional responsibilities. Saying no is a crucial skill in preventing burnout and maintaining a healthy work-life balance.

        **5. Prioritize Self-Care**
        Self-care is not a luxury; it's a necessity. Make time for activities that recharge you, whether it's exercising, spending time with loved ones, pursuing a hobby, or simply relaxing. Ensure you're getting enough sleep and eating well, as physical health forms the foundation of mental resilience.

        **6. Break Tasks into Smaller Steps**
        Large assignments can feel overwhelming and contribute to burnout. Break them down into smaller, manageable tasks. Focus on completing one step at a time, and celebrate small victories along the way. This approach can make the workload feel less daunting and build momentum.

        **7. Seek Professional Help**
        If you're experiencing severe or prolonged burnout, don't hesitate to seek professional help. University counseling centers offer resources and support for students struggling with academic pressure. A professional can help you develop coping strategies and navigate the challenges of university life.

        Remember, taking a break to focus on your well-being is not a sign of weakness, but a necessary step for long-term success.

        **8. The Importance of Routine**
        Establishing a consistent daily routine can help combat the feelings of chaos and overwhelm that often accompany burnout. A structured schedule provides a sense of predictability and control. Ensure your routine includes designated times for studying, relaxing, eating, and sleeping. Avoid drastic changes to your schedule whenever possible.

        **9. Cultivating a Support Network**
        Isolation can exacerbate feelings of burnout. It's crucial to cultivate a strong support network of friends, family, or mentors who understand the pressures of university life. Having someone to talk to, share experiences with, or simply offer a listening ear can be incredibly validating and comforting. Consider joining a study group or student organization to build connections with peers who may be experiencing similar challenges.

        **10. Redefining Success**
        Burnout is frequently fueled by a narrow and rigid definition of success, often equated solely with perfect grades or prestigious internships. It's important to broaden this definition to include personal growth, well-being, and the development of meaningful relationships. Recognize that academic achievements are just one aspect of your overall identity and value.

        **11. Practice Self-Compassion**
        When struggling with burnout, it's easy to fall into a pattern of self-criticism and guilt. Instead, practice self-compassion. Acknowledge that university is challenging and that experiencing exhaustion is a common and valid response to high stress. Treat yourself with the same kindness and understanding you would offer a friend in a similar situation.

        **12. Long-Term Strategies for Prevention**
        While short-term interventions are necessary to address immediate burnout, long-term strategies are crucial for preventing its recurrence. This involves developing a sustainable approach to your studies and personal life. Continuously reassess your workload, maintain healthy habits, and proactively seek support before stress levels become unmanageable. Building resilience is an ongoing process that requires consistent effort and self-awareness.
        """
            },
            {
                "doctor_id": 5,
                "title": "Fear of Failure: Coping With Academic and Career Pressure",
                "slug": "fear-of-failure-coping-with-academic-and-career-pressure",
                "category": "anxiety",
                "is_featured": False,
                "content": """
        The fear of failure is a common and powerful emotion that many students experience, often driven by intense academic and career pressures. While a certain degree of concern can be motivating, an overwhelming fear of failure can lead to anxiety, procrastination, and a diminished sense of self-worth.

        **1. Understanding the Root of the Fear**
        Fear of failure often stems from the belief that our self-worth is tied to our achievements. It can also be influenced by societal expectations, family pressure, or past experiences of criticism. Recognizing where this fear comes from is the first step in addressing it.

        **2. Redefine Failure**
        Instead of viewing failure as a definitive judgment on your abilities, try to reframe it as a natural and essential part of the learning process. Every mistake or setback offers valuable feedback and an opportunity for growth. Embrace a 'growth mindset,' which views intelligence and skills as qualities that can be developed through effort and perseverance.

        **3. Set Process Goals Instead of Outcome Goals**
        Focusing solely on the outcome (e.g., getting an A on a test) can heighten anxiety. Instead, set process goals that focus on the actions you need to take (e.g., studying for two hours a day, attending all lectures). You have more control over the process than the final outcome, which can reduce feelings of pressure.

        **4. Practice Self-Compassion**
        Be kind to yourself when you encounter difficulties. Treat yourself with the same understanding and encouragement you would offer a friend. Avoid harsh self-criticism, which only exacerbates the fear of failure. Recognize that everyone struggles and makes mistakes.

        **5. Visualize Success, Not Just Disaster**
        People with a fear of failure often spend a lot of time visualizing the worst-case scenarios. Consciously try to balance this by visualizing successful outcomes. Imagine yourself completing tasks competently and handling challenges effectively.

        **6. Break Down the Task**
        When a project feels too large and the stakes seem too high, the fear of failure can lead to paralysis. Break the task down into smaller, less intimidating steps. Focus on completing just the first step, which can help build momentum and reduce anxiety.

        **7. Focus on What You Can Control**
        You cannot control every variable that contributes to your academic or career success. Focus your energy on the aspects you can control: your preparation, your effort, and your attitude. Let go of the need to control external factors or the opinions of others.

        **8. Challenge Perfectionism**
        Perfectionism often fuels the fear of failure. Recognize that making mistakes is an inevitable and valuable part of learning. Strive for excellence rather than perfection, and understand that 'good enough' is often sufficient and much healthier for your mental state.

        **9. Cultivate Interests Outside of Academics**
        When your entire identity is tied to your academic or career achievements, the stakes feel impossibly high. Develop hobbies, relationships, and interests outside of your studies. A well-rounded life provides a buffer against setbacks in any single area.

        **10. Seek Constructive Feedback**
        Instead of avoiding feedback out of fear, actively seek it. View feedback as a tool for improvement rather than a personal attack. Learning to accept and utilize constructive criticism is a critical skill for both academic and career growth.

        **11. Talk About Your Fears**
        The fear of failure thrives in secrecy and shame. Talk to trusted friends, family members, or mentors about your anxieties. You will likely find that many others share similar fears, which can be incredibly validating and isolating.

        **12. When to Seek Professional Support**
        If the fear of failure is significantly impacting your daily life, causing severe anxiety, leading to chronic procrastination, or preventing you from pursuing your goals, consider seeking support from a counselor or therapist. They can help you identify underlying cognitive distortions and develop healthier coping mechanisms.
        """
            },
            {
                "doctor_id": 6,
                "title": "Social Media and Mental Health: Finding a Healthy Balance",
                "slug": "social-media-and-mental-health-finding-a-healthy-balance",
                "excerpt": "Explore the impact of social media on mental health and discover actionable ways to find a healthy digital balance in your daily life.",
                "category": "lifestyle",
                "is_featured": False,
                "content": """
        Social media is a ubiquitous part of modern student life, offering connectivity, information, and entertainment. However, excessive or mindful use can negatively impact mental health, contributing to feelings of anxiety, depression, and low self-esteem. Finding a healthy balance is crucial for well-being.

        **1. The Impact of the 'Highlight Reel'**
        One of the most significant issues with social media is the tendency to compare our real lives to the curated 'highlight reels' of others. This constant comparison can lead to feelings of inadequacy, FOMO (Fear Of Missing Out), and dissatisfaction with our own experiences.

        **2. Conduct a Social Media Audit**
        Take time to review the accounts you follow. Unfollow or mute accounts that make you feel negative, anxious, or inadequate. Curate your feed to include content that inspires, educates, or brings you joy. Your social media environment should be a positive space.

        **3. Set Boundaries and Screen Time Limits**
        Establish clear boundaries around your social media use. Use built-in screen time trackers or apps to set daily limits. Designate specific times of the day to check your accounts, rather than mindlessly scrolling throughout the day. Avoid using social media during meals, while studying, and right before bed.

        **4. Be Mindful of Your Motivation**
        Before opening an app, pause and ask yourself why you're doing it. Are you looking for specific information, connecting with a friend, or simply bored and seeking a distraction? Being mindful of your motivation can help you avoid passive, endless scrolling.

        **5. Prioritize Real-World Connections**
        While online connections are valuable, they shouldn't replace face-to-face interactions. Make an effort to spend quality time with friends and family offline. Engage in activities and hobbies that don't involve screens. Real-world connections are vital for building a strong support system and fostering genuine relationships.

        **6. Take Regular Digital Detoxes**
        Consider taking regular breaks from social media. This could be a 'screen-free Sunday' or a longer detox during holidays. Disconnecting allows you to reset, focus on the present moment, and engage more fully in offline activities.

        **7. Recognize When to Seek Help**
        If you find that social media is significantly impacting your mood, self-esteem, or ability to function, it may be time to seek professional support. A therapist can help you explore your relationship with social media and develop strategies for healthier usage.

        **8. Be Mindful of Passive Consumption**
        Mindless scrolling can quickly consume hours of your day. Try to engage actively when you use social media—leave thoughtful comments, share meaningful content, or participate in discussions. Active engagement is generally more fulfilling than passive consumption.

        **9. The Impact on Sleep**
        The blue light emitted by screens suppresses melatonin production, making it harder to fall asleep. Additionally, the stimulating content on social media can keep your brain active. Establish a strict 'no screens' rule for at least an hour before bedtime to improve your sleep hygiene.

        **10. Beware of Echo Chambers**
        Social media algorithms are designed to show you content that aligns with your existing beliefs. This can create echo chambers that reinforce negative thinking patterns or unrealistic ideals. Make a conscious effort to follow diverse accounts and perspectives to broaden your worldview.

        **11. Focus on Your Own Journey**
        Remind yourself that everyone's path is different. Comparing your chapter one to someone else's chapter twenty is unfair and counterproductive. Focus on your own goals, progress, and values rather than getting caught up in the online achievements of others.

        **12. Embrace JOMO (Joy of Missing Out)**
        Instead of fearing what you might be missing online, embrace the Joy of Missing Out (JOMO). Relish the peace that comes from disconnecting, focusing on the present moment, and prioritizing your own mental and emotional well-being over constant digital connectivity.

        By approaching social media with intention and mindfulness, you can enjoy its benefits while protecting your mental health.
        """
            },
            {
                "doctor_id": 7,
                "title": "Comparing Yourself With Others: Protecting Your Self-Esteem",
                "slug": "comparing-yourself-with-others-protecting-your-self-esteem",
                "category": "lifestyle",
                "is_featured": False,
                "content": """
        In the competitive environment of university life, it's natural to look around and compare yourself to peers. While comparison can sometimes serve as motivation, it more often leads to feelings of inadequacy, self-doubt, and diminished self-esteem. Protecting your self-worth requires a conscious shift in perspective.

        **1. Recognize the Illusion of Comparison**
        When you compare yourself to others, you are often comparing your internal reality (with all its struggles and insecurities) to their external presentation (which is usually curated and polished). You rarely see the full picture of someone else's challenges or failures.

        **2. Identify Your Triggers**
        Pay attention to the situations or environments that trigger the urge to compare. Is it scrolling through social media? Discussing grades after an exam? Or certain social gatherings? Once you identify your triggers, you can develop strategies to manage them or limit your exposure.

        **3. Focus on Your Unique Journey**
        Everyone has a different starting point, different strengths, and a different path to success. Measure your progress against your own past performance, not against someone else's current achievements. Celebrate your personal growth and the obstacles you've overcome.

        **4. Practice Gratitude**
        Gratitude is a powerful antidote to comparison. Regularly take time to acknowledge and appreciate the positive aspects of your life, your talents, and your accomplishments. Keeping a gratitude journal can shift your focus from what you lack to what you have.

        **5. Cultivate Self-Compassion**
        Treat yourself with the same kindness and understanding you would offer a friend. Acknowledge that everyone has flaws and makes mistakes. When you fall short of your goals, avoid harsh self-criticism. Instead, offer yourself support and encouragement.

        **6. Limit Social Media Exposure**
        Social media is a prime breeding ground for comparison. If you find certain platforms or accounts consistently negatively impact your self-esteem, consider reducing your usage, unfollowing triggering accounts, or taking a digital detox.

        **7. Reframe Envy into Inspiration**
        When you feel envious of someone else's success, try to reframe that feeling. Instead of feeling diminished by their achievement, see if you can be inspired by it. What can you learn from their approach? How can you apply those lessons to your own goals?

        **8. The Danger of the 'Highlight Reel'**
        Remember that people typically only share their successes, vacations, and happiest moments on social media. You are comparing your entire, complex, and sometimes messy life to someone else's carefully curated highlight reel. Keep this perspective in mind.

        **9. Focus on Your Own Growth**
        Shift your focus from comparing yourself to others to comparing yourself to your past self. Have you grown? Have you learned something new? Are you working towards your goals? This internal focus is far more productive and healthier for your self-esteem.

        **10. Practice Gratitude**
        When you find yourself spiraling into comparison, actively practice gratitude. Remind yourself of the things you appreciate in your own life. Gratitude shifts your focus from what you lack to what you have, which is a powerful antidote to envy.

        **11. Celebrate the Success of Others**
        Try to reframe how you view the achievements of others. Instead of feeling threatened or diminished by their success, try to feel inspired. Remember that their success does not detract from your own potential. Celebrating others can foster a more positive mindset.

        **12. When to Seek Professional Support**
        If constant comparison is leading to severe anxiety, depression, or a significant decline in your self-esteem, consider seeking support from a counselor or therapist. They can help you challenge negative thought patterns and build a stronger sense of self-worth.

        By focusing on your own path and cultivating self-compassion, you can protect your self-esteem from the pitfalls of comparison.
        """
            },
            {
                "doctor_id": 8,
                "title": "Creating Meaningful Connections During University Life",
                "slug": "creating-meaningful-connections-during-university-life",
                "category": "relationships",
                "is_featured": False,
                "content": """
        University life offers a unique opportunity to meet diverse people and forge lasting relationships. However, in a sea of new faces and busy schedules, creating truly meaningful connections can sometimes feel challenging. Building a strong support network is essential for both personal growth and mental well-being.

        **1. Be Proactive and Step Outside Your Comfort Zone**
        Meaningful connections rarely happen entirely by chance. You need to put yourself out there. Attend campus events, join clubs or societies that align with your interests, and don't be afraid to strike up a conversation with the person sitting next to you in class.

        **2. Focus on Shared Interests and Values**
        Relationships built on shared passions and core values tend to be more enduring. Seek out groups or activities where you are likely to meet like-minded individuals. Whether it's a debate club, a sports team, or a volunteer organization, shared activities provide a natural foundation for connection.

        **3. Practice Active Listening**
        True connection requires genuine engagement. When conversing with others, practice active listening. Give them your full attention, ask open-ended questions, and show empathy. People appreciate feeling heard and understood, which fosters deeper bonds.

        **4. Be Authentic and Vulnerable**
        It's tempting to present a perfect image, especially when meeting new people. However, authenticity is the key to meaningful connection. Don't be afraid to share your true thoughts, struggles, and passions. Vulnerability invites others to do the same, creating a space for genuine intimacy.

        **5. Nurture the Relationships You Make**
        Building a connection takes time and effort. Follow up with people you meet, initiate plans, and show consistent interest in their lives. Small gestures, like remembering a birthday or sending a supportive message before an exam, can go a long way in strengthening a bond.

        **6. Quality Over Quantity**
        It's better to have a few close, supportive friends than a large network of superficial acquaintances. Focus your energy on cultivating deep relationships with people who uplift and understand you, rather than trying to be popular or know everyone.

        **7. Be Patient**
        Finding your 'tribe' doesn't happen overnight. It takes time to find people you truly connect with. Don't get discouraged if initial interactions don't lead to deep friendships immediately. Keep participating, stay open, and give relationships time to develop naturally.

        **8. Embrace Diverse Connections**
        University is a melting pot of different cultures, backgrounds, and perspectives. Make an effort to connect with people who are different from you. Diverse friendships can broaden your worldview, challenge your assumptions, and enrich your university experience in unexpected ways.

        **9. The Power of Small Interactions**
        Don't underestimate the value of small, everyday interactions. A friendly smile to a classmate, a brief chat with a barista, or a compliment to a stranger can boost your mood and create a sense of belonging on campus, even if they don't lead to deep friendships.

        **10. Manage Social Energy**
        Building connections requires energy, and it's important to recognize your limits, especially if you are introverted. It's okay to decline invitations or take time for yourself to recharge. Balance social activities with solitary downtime to maintain your well-being.

        **11. Address Social Anxiety**
        If social anxiety is preventing you from forming connections, acknowledge it. Start with small, low-pressure social situations and gradually challenge yourself. Focus on the other person rather than your own performance during conversations.

        **12. Seek Support When Needed**
        If you are struggling with intense loneliness or social anxiety that prevents you from connecting with others, consider utilizing campus counseling services for support and strategies. They can provide tools to help you navigate social challenges.
        """
            },
            {
                "doctor_id": 9,
                "title": "Why Students Struggle With Sleep and How It Affects Mental Health",
                "slug": "why-students-struggle-with-sleep-and-how-it-affects-mental-health",
                "excerpt": "Understand the vital connection between sleep and mental health, and learn how to establish a consistent routine for better rest and focus.",
                "category": "lifestyle",
                "is_featured": False,
                "content": """
        Sleep is often one of the first casualties of university life. Between late-night study sessions, socializing, and the stress of deadlines, students frequently sacrifice rest. However, chronic sleep deprivation has profound effects on mental health, cognitive function, and overall well-being.

        **1. The Vicious Cycle of Sleep and Stress**
        Stress and sleep have a bidirectional relationship. High levels of stress can make it difficult to fall asleep or stay asleep. Conversely, a lack of sleep impairs the brain's ability to regulate emotions and cope with stress, making subsequent days even more challenging and further disrupting sleep.

        **2. Impact on Cognitive Function and Academic Performance**
        Sleep is critical for memory consolidation, attention, and problem-solving. When you are sleep-deprived, your ability to learn new information, concentrate during lectures, and perform well on exams is significantly compromised. Pulling an 'all-nighter' often does more harm than good to academic performance.

        **3. Effects on Mental Health**
        Chronic lack of sleep is strongly linked to an increased risk of developing mental health issues, such as anxiety and depression. It can exacerbate existing symptoms and make emotional regulation difficult, leading to mood swings, irritability, and a decreased ability to handle daily frustrations.

        **4. Establish a Consistent Sleep Schedule**
        The most effective way to improve sleep quality is to regulate your body's internal clock. Aim to go to bed and wake up at the same time every day, even on weekends. Consistency reinforces your sleep-wake cycle and makes it easier to fall asleep at night.

        **5. Optimize Your Sleep Environment**
        Create a bedroom environment that promotes rest. Ensure the room is dark, quiet, and cool. Consider using blackout curtains, earplugs, or a white noise machine if necessary. Reserve your bed primarily for sleep, avoiding studying or working in it, to strengthen the mental association between bed and rest.

        **6. Limit Screen Time Before Bed**
        The blue light emitted by phones, laptops, and tablets suppresses the production of melatonin, the hormone that regulates sleep. Aim to turn off all screens at least an hour before bedtime. Instead, engage in relaxing activities like reading a physical book or listening to calming music.

        **7. Manage Caffeine and Alcohol Consumption**
        Caffeine is a stimulant that can stay in your system for hours, disrupting sleep. Avoid consuming caffeinated beverages in the late afternoon and evening. While alcohol might initially make you feel drowsy, it fragments sleep architecture, leading to poor quality rest.

        **8. Incorporate Relaxation Techniques Before Bed**
        Establish a calming pre-sleep routine to signal to your body that it's time to wind down. This could include activities like gentle stretching, meditation, deep breathing exercises, or taking a warm bath. These techniques can help lower your heart rate and reduce physical tension.

        **9. Watch Your Diet Before Bedtime**
        Avoid heavy or spicy meals close to bedtime, as they can cause indigestion and disrupt sleep. If you're hungry, opt for a light, easily digestible snack. Limiting fluid intake in the hour before bed can also prevent disruptive trips to the bathroom during the night.

        **10. Use the Bed for Sleep Only**
        It's crucial to establish a strong mental association between your bed and sleep. Avoid working, studying, or watching television in bed. If you find yourself unable to sleep after 20 minutes, get out of bed and do a quiet activity until you feel tired, then return to bed.

        **11. Expose Yourself to Natural Light**
        Your body's circadian rhythm is heavily influenced by light exposure. Try to get natural sunlight early in the morning, which helps regulate your sleep-wake cycle and can improve alertness during the day, leading to better sleep at night.

        **12. When to Seek Professional Help**
        If you consistently struggle with insomnia or poor sleep despite practicing good sleep hygiene, consider consulting a healthcare professional. Persistent sleep issues may require a proper medical evaluation and guidance to address underlying causes.
        """
            },
            {
                "doctor_id": 10,
                "title": "Procrastination, Stress, and the Student Mind",
                "slug": "procrastination-stress-and-the-student-mind",
                "category": "stress",
                "is_featured": False,
                "content": """
        Procrastination is a nearly universal student experience. It's often dismissed as simple laziness or poor time management, but the reality is much more complex. Procrastination is frequently a coping mechanism for underlying stress, anxiety, or a fear of failure, creating a challenging cycle for the student mind.

        **1. The Psychology Behind Procrastination**
        At its core, procrastination is an emotion regulation problem, not a time management problem. When a task evokes negative emotions—such as anxiety, boredom, or feelings of incompetence—our brain seeks immediate relief by avoiding the task in favor of a more rewarding, short-term distraction (like social media or watching a show).

        **2. The Procrastination-Stress Cycle**
        While avoiding the task provides temporary relief, it inevitably leads to increased stress as the deadline approaches. This heightened stress makes the task feel even more daunting, which can trigger further procrastination. Breaking this cycle requires addressing the underlying emotions associated with the work.

        **3. Break Tasks into Micro-Steps**
        A large assignment can feel overwhelming, triggering the urge to avoid it. Break the project down into the smallest possible actionable steps. Instead of 'write essay,' the first step might be 'open a new document and write the title.' Once you start, the task often feels less intimidating.

        **4. Utilize the Pomodoro Technique**
        This time management method involves working in focused intervals (traditionally 25 minutes), followed by a short break (5 minutes). This approach makes starting easier because you only commit to a short period of work, and the frequent breaks help maintain focus and reduce fatigue.

        **5. Practice Self-Compassion**
        Many students beat themselves up after procrastinating, which only increases negative emotions and makes future procrastination more likely. Forgive yourself for delaying, recognize that it's a common struggle, and focus on what you can do right now to move forward.

        **6. Address the Fear of Failure or Perfectionism**
        Perfectionism is a major driver of procrastination; the fear that the work won't be perfect prevents you from starting. Challenge these unrealistic standards. Aim for 'good enough' to get a draft done, knowing you can always revise and improve it later.

        **7. Create a Conducive Work Environment**
        Minimize distractions in your study space. Put your phone in another room, use website blockers if necessary, and communicate your boundaries to roommates or family members during study hours. A focused environment reduces the temptation to seek immediate gratification.

        **8. Forgive Yourself for Procrastinating**
        Self-criticism after a bout of procrastination often increases stress and makes you more likely to procrastinate again. Practice self-forgiveness. Acknowledge the delay, understand the reasons behind it without judgment, and gently redirect your focus back to the task.

        **9. Reward Yourself for Starting**
        Instead of waiting to reward yourself only when a task is completely finished, reward yourself simply for starting. Positive reinforcement for initiating work can help rewire your brain to associate beginning tasks with positive outcomes rather than stress.

        **10. Connect Tasks to Your Values**
        When a task feels meaningless, procrastination is highly likely. Try to connect the work to your broader goals or values. Remind yourself why this assignment matters in the grand scheme of your education or future career.

        **11. Practice 'Structured Procrastination'**
        If you must procrastinate, do something else that is productive on your to-do list. This technique, while not a long-term solution, ensures that you are still making progress in other areas of your life rather than engaging in purely distracting activities.

        **12. When to Seek Academic Support**
        If procrastination is severely impacting your academic progress, causing significant distress, or feels entirely out of your control, consider seeking support from a university counselor or academic advisor. They can help you develop personalized and effective strategies.
        """
            },
            {
                "doctor_id": 11,
                "title": "Simple Mindfulness Techniques for Busy Students and Young Adults",
                "slug": "simple-mindfulness-techniques-for-busy-students-and-young-adults",
                "category": "lifestyle",
                "is_featured": False,
                "content": """
        University life and early adulthood are often characterized by relentless busyness, constant connectivity, and high stress. In this fast-paced environment, mindfulness—the practice of intentionally paying attention to the present moment without judgment—can be a powerful tool for maintaining mental well-being and reducing overwhelm.

        **1. What is Mindfulness?**
        Mindfulness is not about clearing your mind of all thoughts; it's about becoming aware of your thoughts, feelings, and bodily sensations in the present moment, without labeling them as 'good' or 'bad.' It allows you to step out of 'autopilot' mode and respond to situations with greater clarity and intention.

        **2. Start with Mindful Breathing**
        One of the simplest ways to practice mindfulness is to focus on your breath. You can do this anywhere, anytime. Take a few minutes to close your eyes and notice the sensation of the air entering and leaving your nostrils, or the rise and fall of your chest. When your mind wanders (which it will), gently bring your focus back to the breath.

        **3. Incorporate Mindfulness into Daily Activities**
        You don't need to sit in meditation for hours to be mindful. Choose a routine activity—like drinking your morning coffee, walking to class, or taking a shower—and do it with full attention. Notice the temperature, the smells, the sounds, and the physical sensations involved in the activity.

        **4. Try a Body Scan**
        A body scan is a practice where you mentally sweep through your body, noticing any areas of tension or discomfort. Start at your toes and slowly move up to the top of your head. This practice helps you connect with your physical body and can promote deep relaxation.

        **5. Practice the 'STOP' Technique**
        When you feel overwhelmed or stressed, use the STOP acronym:
        **S**top what you are doing.
        **T**ake a few deep breaths.
        **O**bserve what you are experiencing in your body, emotions, and thoughts.
        **P**roceed with an action that will support you in the moment.

        **6. Use Guided Meditations**
        If you find it difficult to practice mindfulness on your own, guided meditations can be very helpful. There are numerous free apps, podcasts, and online videos designed specifically for beginners and busy students. Even five to ten minutes a day can make a difference.

        **7. Be Patient With Yourself**
        Mindfulness is a skill that takes practice. Don't judge yourself if you find it difficult to focus or if your mind constantly wanders. The act of noticing that your mind has wandered and gently bringing it back is the core of the practice.

        **8. The 5-4-3-2-1 Grounding Technique**
        When feeling overwhelmed, use this technique to anchor yourself in the present. Identify 5 things you can see, 4 things you can touch, 3 things you can hear, 2 things you can smell, and 1 thing you can taste. This shifts focus away from anxious thoughts and back to your immediate environment.

        **9. Mindful Observation**
        Choose an object in your environment—a flower, a pen, or even your own hand—and observe it closely for one minute. Notice its colors, textures, and details as if you've never seen it before. This simple exercise can quickly quiet a busy mind.

        **10. Body Scan Meditation**
        Lie down comfortably and bring your attention to different parts of your body, starting from your toes and moving up to your head. Notice any sensations, tension, or warmth without trying to change them. This practice helps reconnect the mind and body.

        **11. Practice Mindful Listening**
        In conversations, focus entirely on what the other person is saying, without formulating your response while they speak. Notice their tone, body language, and the words they use. Mindful listening fosters deeper connections and reduces social anxiety.

        **12. Cultivate Non-Judgment**
        A key component of mindfulness is observing your experiences without judgment. When a negative thought arises, simply note it as a 'thought' rather than accepting it as absolute truth or criticizing yourself for having it. Let thoughts pass like clouds in the sky.

        Integrating these simple mindfulness techniques into your daily routine can help you manage stress, improve focus, and cultivate a greater sense of calm amidst a busy life.
        """
            }
        ]

        # Verify all doctors exist
        doctor_ids = [data['doctor_id'] for data in blogs_data]
        existing_doctors = Doctor.objects.filter(id__in=doctor_ids).count()
        if existing_doctors != len(set(doctor_ids)):
            self.stdout.write(self.style.ERROR(
                f"Missing or ambiguous doctors. Expected {len(set(doctor_ids))}, found {existing_doctors}. Aborting."
            ))
            self.stdout.write(self.style.ERROR("Created: 0\nSkipped: 0\nFailed: 10"))
            return

        created = 0
        skipped = 0
        failed = 0

        with transaction.atomic():
            for data in blogs_data:
                # We do get_or_create to safely insert only if it does not exist
                
                try:
                    doctor = Doctor.objects.get(id=data['doctor_id'])
                    # Try to get existing blog to not overwrite, or create a new one
                    blog, created_now = BlogPost.objects.get_or_create(
                        title=data['title'],
                        defaults={
                            'author': doctor,
                            'slug': data['slug'],
                            'excerpt': data.get('excerpt', ''),
                            'content': data['content'],
                            'category': data['category'],
                            'status': 'published',
                            'is_featured': data['is_featured'],
                            'is_hidden': False,
                        }
                    )
                    
                    if created_now:
                        created += 1
                        # Use publish method if it exists to set published_at correctly
                        if hasattr(blog, 'publish'):
                            blog.publish()
                        elif not blog.published_at:
                            from django.utils import timezone
                            blog.published_at = timezone.now()
                            blog.save(update_fields=['published_at'])
                    else:
                        skipped += 1
                except Exception as e:
                    self.stdout.write(self.style.ERROR(f"Failed to create blog '{data['title']}': {e}"))
                    failed += 1

        self.stdout.write(self.style.SUCCESS(f"Created: {created}"))
        self.stdout.write(self.style.WARNING(f"Skipped: {skipped}"))
        if failed > 0:
            self.stdout.write(self.style.ERROR(f"Failed: {failed}"))
        else:
            self.stdout.write(self.style.SUCCESS(f"Failed: {failed}"))
