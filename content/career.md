# MegaNaukri Career Intelligence bank
# ------------------------------------
# Posted at 9 PM on Monday + Thursday (Wednesday too if no Free Resource is ready).
# Monday picks a post from the pillar that won Sunday's poll. Thursday takes the next unused post.
# Used posts are remembered in state.json, so nothing repeats.
#
# Format of each post:
#   === <id> | <pillar>            pillars: resume, replies, interview, safety, proof, strategy
#   hook: text on the image card (*word* = orange colour)
#   card_sub / card_box / card_points (a|b|c) / card_tag / card_chip: extra text on the premium card
#   (illustration: content/cards/raw/<id>.jpg from Gemini -> python card_maker.py <id> -> content/cards/<id>.png)
#   (blank line, then the Telegram text. A line in **double stars** becomes a bold heading.)
#
# To add posts: copy a block, give it a new id, write it. Keep each post under ~2500 characters.

=== ci-015 | resume
hook: Your resume is not getting rejected. It is not getting *read*.
card_sub: Fix the top third of your resume today.
card_box: Top 1/3 should show
card_points: Your target role|Skills from the job post|Proof: what you built
card_tag: Resume
card_chip: Not read. Skipped.

Most fresher resumes are rejected in the first few seconds. Not because the student is weak, but because the top of the resume says nothing useful.

**Why it fails**
Recruiters and ATS software look at the top third first. If it starts with "Career Objective: To work in a reputed organisation...", there is nothing to match with the job.

**The fix**
Make the top third answer 3 questions:
1. Which role do you want?
2. Which skills from the job post do you have?
3. What have you built with them?

**📋 Copy this summary (edit the brackets)**
"[Degree + branch] graduate, [year] batch. Built [project name] using [skill 1], [skill 2] and [skill 3]. Looking for a [job role] role where I can work on [one keyword from the job post]."

**🎯 Today's task**
Open one job post you want. Write down 5 skills it asks for. Check if at least 3 of them are visible in the top half of your resume. If not, move them up.

=== ci-016 | replies
hook: "Sir please refer me" gets *ignored*. Send this instead.
card_sub: Make the referral a 30-second job for them.
card_box: A good referral ask has
card_points: Exact job link or Job ID|2 lines on why you fit|Resume link + polite exit
card_tag: Referral
card_chip: Seen. No reply.
card_chip_pos: 540,885

Employees get many referral requests every week. Most are one line with no job link, no resume and no reason. They are ignored because they create work for the employee.

**Why it fails**
The employee has to search the job, read your profile and guess if you fit. Nobody does that for a stranger.

**The fix**
Make the referral a 30-second job for them: exact job link or Job ID, 2 lines on why you fit, resume link, and a polite exit.

**📋 Copy this message (LinkedIn)**
"Hi [Name], I am [your name], a [year] [degree] graduate. I am applying for [Job title], Job ID [ID] at [Company]: [link].
I match it because I have built [project] using [skill from the job post].
Resume: [Drive link, view access on].
If you feel I am a fit, a referral would mean a lot. If not, no problem at all. Thank you!"

**🎯 Today's task**
Pick 1 company, find 3 employees on LinkedIn (same college or same city first), and send this message with the real Job ID.

=== ci-017 | interview
hook: "Tell me about yourself" is not your *biography*.
card_shift: 110
card_sub: Answer in 60 seconds, not 3 minutes.
card_box: Use this order
card_points: Present: who you are now|Past: 1-2 proofs|Future: why this role
card_tag: Interview

Most freshers start with their name, father's job, school marks and hobbies. The interviewer already has your resume. They want to know why you fit this job.

**Why it fails**
A 3-minute life story has no point. The interviewer gets bored before you reach the useful part.

**The fix: Present → Past → Future (60 seconds)**
Present: what you are now.
Past: 1-2 proofs (project, internship, skill).
Future: why this role at this company.

**📋 Copy this structure**
"I am [name], a [year] [degree] graduate in [branch] from [college].
In my final year, I built [project] using [skills]. It [what it does / result].
I also [internship / certification / hackathon, only if true].
Now I want to start my career as a [role], and [company] is a good fit because [one real reason from their website or job post]."

**🎯 Today's task**
Write your answer using this structure. Say it out loud with a timer. Cut it until it fits in 60-75 seconds.

=== ci-018 | safety
hook: If a company asks you for *money*, it is not a job.
card_sub: Real companies never charge you to hire you.
card_box: Before you share anything
card_points: Job on official careers page|Email from company domain|Search: company + fraud
card_tag: Safety
card_chip: Pay ₹ to join? Scam.

Fake job offers are rising, and freshers are the main target because they are hopeful and in a hurry.

**Red flags (any one is enough to stop)**
• Registration fee, training fee, laptop or "security" deposit
• Offer letter without any real interview
• HR talks only on WhatsApp or Telegram and avoids a video call
• Email from Gmail / Yahoo instead of the company domain
• "Pay today or the seat will go"

**The fix: 3 checks before you share anything**
1. Find the same job on the company's official careers page.
2. Check the email domain matches the official website.
3. Search "[company name] fraud" or "[company name] fake offer".

**📋 Copy this reply to a suspicious HR**
"Thank you. Could you please share this opening's link on your official careers page and send the offer from your company email ID? I will continue after that."
A real HR will not have a problem with this.

**🎯 Today's task**
Forward this post to one friend who is applying for jobs right now. This one message can save someone's money.

=== ci-019 | proof
hook: No experience? Show *proof* instead.
card_sub: One finished project beats 10 tutorials.
card_box: Your README should show
card_points: Problem it solves|Tech you used|Live link + screenshots
card_tag: Projects

"Experience required" scares freshers. But for fresher roles, what most recruiters really want is proof that you can do the work.

**Why it fails**
A resume that only lists "Python, Java, SQL, HTML" proves nothing. Anyone can type skill names.

**The fix**
One small, finished project with a clear README beats 10 half-done tutorials. Keep it on GitHub with a live link if possible.

**📋 Copy this README structure**
Project name: one line on what it does
Problem: who has this problem and why it matters
Tech used: [language, framework, database]
What I built: 3 bullet points of features
What I learned / challenges: 2 lines
Live link + screenshots

**🎯 Today's task**
Pick your best project. Write this README for it today, even if the project is small. Then put the GitHub link at the top of your resume.

=== ci-020 | resume
hook: Stop writing "hardworking team player". Write *results*.
card_sub: Write actions and results, not adjectives.
card_box: Every bullet point
card_points: Action verb|What you did + tool|Result (only if true)
card_tag: Resume

Every fresher resume says "hardworking, quick learner, team player". So the recruiter skips those words completely.

**Why it fails**
Adjectives are claims. Recruiters trust actions and results.

**The fix: one formula for every bullet**
Action verb + what you did + tool used + result (only if true)

Before: "Worked on a website project."
After: "Built a college event registration website using React and Firebase, used by students during the annual fest."

Before: "Good at SQL."
After: "Wrote SQL queries with joins and group by to create a monthly sales report in my internship."

**📋 Action verbs you can use**
Built, Designed, Developed, Automated, Tested, Fixed, Analysed, Created, Improved, Deployed

**🎯 Today's task**
Rewrite 3 bullets in your resume using the formula. Never add a number or result that is not true. Recruiters ask about it.

=== ci-021 | interview
hook: "Any questions for us?" Never say *no*.
card_sub: Your last question is what they remember.
card_box: Ask about
card_points: A normal day in the team|Skills to learn before joining|How training works
card_tag: Interview

At the end of almost every interview, you get this question. Saying "No, everything is clear" ends the interview on a flat note.

**Why it matters**
Your question shows interest and preparation. It is the last thing they remember.

**📋 Copy any 2 of these**
1. "What does a normal day look like for a fresher in this team?"
2. "Which skills should I start learning before joining, so I can contribute faster?"
3. "How does the training period work for new joiners?"
4. "What do top performers in this role do differently in their first 6 months?"

**Avoid in the first round**
Salary, leaves, work from home, "how soon can I get promoted". Ask these to HR after you clear the rounds.

**🎯 Today's task**
Save this post. Pick your 2 questions and write them in your interview notes now.

=== ci-022 | strategy
hook: 100 applications, zero replies? Send *20* good ones.
card_sub: Apply early, apply tailored, track everything.
card_box: The 20-a-week system
card_points: Apply in the first 1-2 days|Tailor summary + skills|Track and follow up
card_tag: Strategy

Mass-applying with the same resume everywhere feels productive but usually gives zero calls.

**Why it fails**
Old job posts are already full of applications. Generic resumes do not match the job keywords.

**The fix: the 20-a-week system**
• Apply within 1-2 days of the job going live. Early applications get seen more.
• Change your resume summary + top skills for each role type (not each company).
• Keep a simple sheet: Company | Role | Date | Link | Status
• Follow up once after 7-10 days if you have an HR or employee contact.

**📋 Copy this daily routine**
11 AM: check new verified jobs on MegaNaukri, apply to the 2 best matches
7 PM: check the evening list, apply to 1-2 more
Sunday: update your sheet, follow up, improve one resume section

**🎯 Today's task**
Make your tracking sheet now with these 5 columns. Add the last 5 jobs you applied to.

=== ci-023 | interview
hook: "Why should we hire you?" Answer with *proof*, not adjectives.
card_sub: Match + proof + value. Not adjectives.
card_box: Your answer should show
card_points: The 2 skills the job needs|Where you already used them|What you will do for them
card_tag: Interview

"Because I am hardworking and passionate" is what most freshers say. It sounds the same in every interview.

**The fix: Match → Proof → Value**
Match: the 2 things this job needs.
Proof: where you already did them.
Value: what you will do for them.

**📋 Copy this structure**
"This role needs [skill 1] and [skill 2]. In my [project / internship], I [what you did with skill 1], and I [what you did with skill 2]. As a fresher, I will need some training, but I can start contributing to [task from the job post] quickly, and I am ready to learn your tools fast."

**Why it works**
You show you read the job post, you give real proof, and you are honest about being a fresher.

**🎯 Today's task**
Take one job you applied to. Fill this structure for it and practise it once out loud.

=== ci-024 | safety
hook: Got an offer? Check these *5 things* before you say yes.
card_sub: Read before you sign. Ask before you join.
card_box: Check these first
card_points: CTC vs monthly in-hand|Bond or service agreement|Never give original documents
card_tag: Offer letter

The excitement of a first offer makes freshers sign without reading. Some problems show up only after joining.

**Check these 5**
1. CTC vs in-hand: CTC includes PF, bonus and other parts. Ask for the monthly in-hand estimate.
2. Bond or service agreement: how many years, and what is the penalty if you leave early?
3. Original documents: no genuine company needs to keep your original certificates. Copies are enough.
4. Joining date and location: written in the offer, not just told on call.
5. Training period: is the salary different during training? Can you be removed if you fail the training test?

**📋 Copy this email to HR**
"Dear [HR name], thank you for the offer for [role]. Before I accept, could you please confirm: (1) the expected monthly in-hand salary, (2) whether there is any bond or service agreement, and (3) the joining date and location? Regards, [Name]"

**🎯 Today's task**
Save this post. Send it to a friend who just got an offer.

=== ci-025 | strategy
hook: Rejected after the final round? Send *this* email.
card_sub: A polite email keeps the door open.
card_box: Send it right
card_points: Within 24 hours|Thank them, ask for feedback|No arguing, no begging
card_tag: Strategy

Most freshers close the tab and move on. A short, polite email keeps the door open, and companies do sometimes come back when another candidate drops out.

**Why it works**
You leave a professional last impression, and you may get feedback you can use in your next interview.

**📋 Copy this email**
"Dear [Name], thank you for the opportunity to interview for [role]. I am disappointed, but I enjoyed learning about [team / product]. If possible, could you share one area I should improve? I would be happy to be considered for future openings. Best regards, [Name]"

**Rules**
• Send it within 24 hours.
• No arguing, no "please reconsider".
• If they reply with feedback, work on it and thank them once.

**🎯 Today's task**
Note down the questions you could not answer in your last interview. Those are your preparation list for this week.

=== ci-026 | proof
hook: Your LinkedIn headline says "Student at XYZ". *Change it today.*
card_sub: Recruiters search by role and skills.
card_box: Headline formula
card_points: Target role|2-3 key skills|Batch or proof
card_tag: LinkedIn

Recruiters search LinkedIn by skills and roles. "Student at XYZ College" matches no search.

**The fix: headline formula**
[Target role] | [2-3 key skills] | [Proof or batch]

**📋 Copy one of these**
"Aspiring Software Engineer | Java, Spring Boot, SQL | 2026 Batch"
"Data Analyst (Fresher) | Excel, SQL, Power BI | Built sales dashboard project"
"Frontend Developer | React, JavaScript, Tailwind | Open to work"

**Also fix these 3**
• Profile photo: clear face, plain background
• About: the same 3-line summary as your resume
• Featured: pin your best project link

**🎯 Today's task**
Update your headline now. It takes 2 minutes and works for you every day after that.
