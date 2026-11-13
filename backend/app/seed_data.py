"""Demo seed data (fictional). Loaded by `python -m app.cli seed`.

This file is plain data: edit the lists below to add organizations, people, skills and
categories. The loader (`app/cli.py`) turns every `key` into a stable UUID, so running
the seed again never creates duplicates.

All passwords here are DEMO-ONLY values for a local development database. Never reuse
them anywhere else.
"""

# DEMO ONLY: shared password of every seeded account.
DEMO_PASSWORD = "demo-pass-2026"  # noqa: S105 - demo-only, documented

# key: short code used below to refer to the organization.
ORGANIZATIONS = [
    {
        "key": "alatoo",
        "name": "Ala-Too Facility Service",
        "slug": "alatoo-service",
        "timezone": "Asia/Bishkek",
    },
    {
        "key": "issyk",
        "name": "Issyk-Kul Building Care",
        "slug": "issyk-care",
        "timezone": "Asia/Bishkek",
    },
]

# Default working hours of every seeded org: (weekday, start, end); 0 = Monday.
# Monday-Friday 09:00-18:00, Saturday and Sunday closed (SLA-01).
WORKING_HOURS = [
    (0, "09:00", "18:00"),
    (1, "09:00", "18:00"),
    (2, "09:00", "18:00"),
    (3, "09:00", "18:00"),
    (4, "09:00", "18:00"),
]

# key: short code used in MEMBERSHIPS. Emails use the reserved .local domain.
USERS = [
    {"key": "admin_a", "email": "admin.a@demo.fixflow.local", "full_name": "Aida Admin"},
    {"key": "disp_a", "email": "dispatcher.a@demo.fixflow.local", "full_name": "Daniyar Dispatch"},
    {"key": "tech_a", "email": "tech.a@demo.fixflow.local", "full_name": "Timur Technician"},
    {"key": "tech_a2", "email": "tech.a2@demo.fixflow.local", "full_name": "Azamat Technician"},
    {"key": "tech_a3", "email": "tech.a3@demo.fixflow.local", "full_name": "Erlan Technician"},
    {"key": "tech_a4", "email": "tech.a4@demo.fixflow.local", "full_name": "Gulnara Technician"},
    {"key": "cust_a", "email": "customer.a@demo.fixflow.local", "full_name": "Kanykei Customer"},
    {"key": "admin_b", "email": "admin.b@demo.fixflow.local", "full_name": "Bakyt Admin"},
    {"key": "disp_b", "email": "dispatcher.b@demo.fixflow.local", "full_name": "Dinara Dispatch"},
    {"key": "tech_b", "email": "tech.b@demo.fixflow.local", "full_name": "Talant Technician"},
    {"key": "tech_b2", "email": "tech.b2@demo.fixflow.local", "full_name": "Ruslan Technician"},
    {"key": "cust_b", "email": "customer.b@demo.fixflow.local", "full_name": "Cholpon Customer"},
    # Member of both organizations with different roles (SEED-03).
    {"key": "multi", "email": "multi@demo.fixflow.local", "full_name": "Meerim Multi-Org"},
]

# (user key, organization key, role). Roles: ADMIN, DISPATCHER, TECHNICIAN, CUSTOMER.
MEMBERSHIPS = [
    ("admin_a", "alatoo", "ADMIN"),
    ("disp_a", "alatoo", "DISPATCHER"),
    ("tech_a", "alatoo", "TECHNICIAN"),
    ("tech_a2", "alatoo", "TECHNICIAN"),
    ("tech_a3", "alatoo", "TECHNICIAN"),
    ("tech_a4", "alatoo", "TECHNICIAN"),
    ("cust_a", "alatoo", "CUSTOMER"),
    ("admin_b", "issyk", "ADMIN"),
    ("disp_b", "issyk", "DISPATCHER"),
    ("tech_b", "issyk", "TECHNICIAN"),
    ("tech_b2", "issyk", "TECHNICIAN"),
    ("cust_b", "issyk", "CUSTOMER"),
    ("multi", "alatoo", "DISPATCHER"),
    ("multi", "issyk", "CUSTOMER"),
]

# Skills per organization.
SKILLS = {
    "alatoo": ["Electrical", "Plumbing", "HVAC", "Carpentry"],
    "issyk": ["Electrical", "Elevators", "Fire safety"],
}

# Service categories: organization key, name, description, default duration (minutes),
# required skill names (must exist in SKILLS of the same organization).
CATEGORIES = [
    {
        "org": "alatoo",
        "name": "Electrical repair",
        "description": "Sockets, lighting, breakers and wiring faults.",
        "duration_minutes": 90,
        "skills": ["Electrical"],
    },
    {
        "org": "alatoo",
        "name": "Air conditioning service",
        "description": "Cleaning, refilling and repair of split systems.",
        "duration_minutes": 120,
        "skills": ["HVAC", "Electrical"],
    },
    {
        "org": "issyk",
        "name": "Elevator inspection",
        "description": "Scheduled safety inspection of passenger elevators.",
        "duration_minutes": 180,
        "skills": ["Elevators"],
    },
]

# Skills of technicians: (user key, organization key, [skill names]).
# Several technicians share skills so the dispatcher has real candidates to choose from.
TECHNICIAN_SKILLS = [
    ("tech_a", "alatoo", ["Electrical", "HVAC"]),
    ("tech_a2", "alatoo", ["Plumbing", "Electrical"]),
    ("tech_a3", "alatoo", ["Carpentry"]),
    ("tech_a4", "alatoo", ["HVAC", "Electrical", "Plumbing"]),
    ("tech_b", "issyk", ["Electrical", "Elevators"]),
    ("tech_b2", "issyk", ["Fire safety", "Electrical"]),
]

# Technician weekly availability defaults to WORKING_HOURS. Exceptions below.
# (user key, organization key, [(weekday, start, end), ...])
TECHNICIAN_AVAILABILITY = [
    # Part-time: mornings only, Monday-Thursday.
    (
        "tech_a3",
        "alatoo",
        [
            (0, "09:00", "13:00"),
            (1, "09:00", "13:00"),
            (2, "09:00", "13:00"),
            (3, "09:00", "13:00"),
        ],
    ),
]

# Time off (vacation, sick leave): (user key, organization key, start date, end date, reason).
TECHNICIAN_TIME_OFF = [
    ("tech_a2", "alatoo", "2026-11-17", "2026-11-19", "Vacation"),
]
