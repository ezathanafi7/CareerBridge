"""Common skills with their official spelling and capital letters.

Used to recognise typing mistakes ("dajngo" -> "Django"). It is not a list of allowed skills: anything else can still
be typed. To add a skill, write it on the line where it fits, between commas.
"""

_SKILLS = """
Python, Java, JavaScript, TypeScript, C, C++, C#, PHP, Ruby, Go, Rust, Kotlin, Swift, Dart, Scala, Perl, R, MATLAB, Julia,
Haskell, Lua, Elixir, Solidity, Assembly, Visual Basic, VB.NET, Objective-C, Bash, PowerShell, Shell Scripting, VBA
HTML, CSS, Sass, Bootstrap, Tailwind CSS, jQuery, React, React Native, Preact, Redux, Angular, Vue.js, Nuxt.js, Next.js,
Nest.js, Svelte, Node.js, Express.js, Django, Django REST Framework, Flask, FastAPI, Laravel, CodeIgniter, Symfony, Spring,
Spring Boot, Hibernate, .NET, ASP.NET, Ruby on Rails, WordPress, Shopify, Wix, Webflow, Flutter, Ionic, Xamarin, Android,
iOS, Android Studio, Xcode, Unity, Unreal Engine, Godot
SQL, NoSQL, MySQL, PostgreSQL, SQLite, MariaDB, MongoDB, Oracle, Microsoft SQL Server, Redis, Cassandra, Firebase, Supabase,
DynamoDB, Elasticsearch, Neo4j, Database Design, Database Management
Docker, Kubernetes, Git, GitHub, GitLab, Bitbucket, Jenkins, Terraform, Ansible, CI/CD, DevOps, Linux, Ubuntu, Unix,
Windows Server, AWS, Azure, Google Cloud, Cloud Computing, Nginx, Apache, Microservices, REST API, GraphQL, Kafka, RabbitMQ,
Postman, Swagger, Selenium, Cypress, Playwright, Jest, JUnit, PyTest, Unit Testing, Software Testing, Manual Testing,
Automation Testing, Quality Assurance, Test Cases, Debugging, Object-Oriented Programming, Data Structures, Algorithms,
Software Development, Web Development, Mobile Development, Backend Development, Frontend Development,
Full Stack Development, Game Development, Embedded Systems, Internet of Things, Arduino, Raspberry Pi, Robotics, Blockchain
Machine Learning, Deep Learning, Artificial Intelligence, Natural Language Processing, Computer Vision, Generative AI,
Prompt Engineering, TensorFlow, PyTorch, Keras, scikit-learn, Pandas, NumPy, Matplotlib, OpenCV, Jupyter, Data Science,
Data Analysis, Data Analytics, Data Engineering, Data Entry, Data Mining, Data Visualisation, Data Visualization,
Data Cleaning, Data Modelling, Data Warehousing, Big Data, Hadoop, Spark, Airflow, Snowflake, Databricks, ETL, Statistics,
Power BI, Tableau, Looker, Looker Studio, Qlik, SPSS, SAS, Stata, Google Analytics, Business Intelligence
Networking, Cisco, CCNA, TCP/IP, Network Security, Cybersecurity, Information Security, Penetration Testing,
Ethical Hacking, Digital Forensics, Wireshark, Kali Linux, Metasploit, Burp Suite, Splunk, Firewalls, IT Support,
Technical Support, Troubleshooting, Help Desk, System Administration, Active Directory, VMware, Virtualization
Microsoft Office, Microsoft Excel, Microsoft Word, Microsoft PowerPoint, Microsoft Teams, Microsoft Access, Outlook, Excel,
Word, PowerPoint, Pivot Tables, VLOOKUP, Google Workspace, Google Sheets, Google Docs, SharePoint, Notion, Slack, Trello,
Asana, Jira, Confluence
Figma, Adobe XD, Sketch, Photoshop, Illustrator, InDesign, Premiere Pro, After Effects, Lightroom, Adobe Creative Suite,
Canva, CorelDRAW, Blender, Maya, 3ds Max, SketchUp, UI/UX Design, UI Design, UX Design, UX Research, Wireframing,
Prototyping, Graphic Design, Web Design, Product Design, Interior Design, Fashion Design, Typography, Branding,
Video Editing, Photography, Videography, Animation, Motion Graphics, 3D Modelling, Storyboarding, Illustration
Marketing, Digital Marketing, Social Media Marketing, Social Media Management, Social Media, Content Marketing,
Content Creation, Content Writing, Copywriting, Technical Writing, Email Marketing, SEO, SEM, Google Ads, Facebook Ads,
TikTok, Market Research, Advertising, Public Relations, Event Management, Event Planning, E-commerce, Sales,
Business Development, Customer Service, Customer Relationship Management, CRM, Salesforce, HubSpot, Telemarketing,
Retail, Merchandising, Negotiation, Journalism, Editing, Proofreading, Translation
Accounting, Bookkeeping, Auditing, Taxation, Payroll, Budgeting, Forecasting, Finance, Financial Analysis,
Financial Reporting, Financial Modelling, Cost Accounting, Accounts Payable, Accounts Receivable, Corporate Finance,
Investment Analysis, Risk Management, Banking, Insurance, SAP, Oracle ERP, ERP, QuickBooks, Xero, SQL Accounting, AutoCount,
Credit Analysis, Internal Audit, Economics, Compliance
Business Analysis, Requirements Gathering, Project Management, Project Planning, Product Management, Agile, Scrum, Kanban,
Waterfall, Stakeholder Management, Operations Management, Process Improvement, Six Sigma, Lean, Strategic Planning,
Human Resources, Recruitment, Training, Employee Relations, Administration, Office Administration, Documentation,
Report Writing, Research, Procurement, Purchasing, Logistics, Supply Chain Management, Inventory Management, Warehousing,
Quality Control, Quality Management, Occupational Safety
AutoCAD, SolidWorks, CATIA, Revit, ANSYS, Civil 3D, Mechanical Design, Electrical Design, Circuit Design, PCB Design, PLC,
SCADA, Manufacturing, Maintenance, Welding, CNC Machining, HVAC, Structural Analysis, Construction Management,
Quantity Surveying, Surveying, GIS, ArcGIS, Architecture, Mechatronics, Electronics, Instrumentation, Piping,
Oil and Gas, Aircraft Maintenance, Automotive
Nursing, Patient Care, First Aid, Pharmacy, Laboratory Skills, Clinical Research, Physiotherapy, Nutrition, Counselling,
Biotechnology, Microbiology, Chemistry, Biology, Physics, Mathematics, Food Safety, Food Preparation, Culinary Arts,
Baking, Barista, Hospitality, Housekeeping, Tourism, Front Desk, Teaching, Tutoring, Lesson Planning,
Early Childhood Education, Coaching, Mentoring, Legal Research, Contract Drafting, Islamic Finance, Halal Certification
"""

_SOFT_SKILLS = """
Communication, Communication Skills, Verbal Communication, Written Communication, Public Speaking, Presentation,
Presentation Skills, Teamwork, Collaboration, Leadership, Team Management, Problem Solving, Critical Thinking,
Analytical Thinking, Analytical Skills, Creativity, Adaptability, Time Management, Organisation, Multitasking,
Attention to Detail, Decision Making, Interpersonal Skills, Emotional Intelligence, Conflict Resolution, Work Ethic,
Self-Motivated, Fast Learner
"""

_SPOKEN_LANGUAGES = """
English, Malay, Bahasa Melayu, Bahasa Malaysia, Mandarin, Cantonese, Tamil, Arabic,
Japanese, Korean, French, German, Spanish
"""


def _names(text):
    return [name.strip() for line in text.splitlines() for name in line.split(",") if name.strip()]


KNOWN_SKILLS = _names(_SKILLS + _SOFT_SKILLS + _SPOKEN_LANGUAGES)
# Left out when skills are imported from a resume, which brings in job skills only
NOT_JOB_SKILLS = {name.lower() for name in _names(_SOFT_SKILLS + _SPOKEN_LANGUAGES)}
