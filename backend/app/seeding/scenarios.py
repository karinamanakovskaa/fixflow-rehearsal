"""Demo request scenarios (SEED-02). Loaded by `app/seeding/requests.py`.

Each scenario is one request: where, what, how urgent, and the path of statuses it has
gone through. Times are relative to the moment the seed runs:

- `Ago(days, at)`: created `days` working days ago at local time `at`;
- `Used(hours)`: created so that `hours` working hours of its SLA clock are used up now
  (HIGH has 8, NORMAL 24, LOW 48; AT_RISK from 75% used, OVERDUE after 100%);
- `Visit(day)`: a technician visit `day` working days from today (negative = past,
  `"today"` = later today). Free slots are found automatically unless `start` is given.

The keys starting with `video-` are referenced by docs/DEMO.md - do not rename them.
"""

from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class Ago:
    days: int
    at: str = "10:00"


@dataclass(frozen=True)
class Used:
    hours: float


@dataclass(frozen=True)
class Visit:
    day: int | Literal["today"]
    tech: str | None = None  # seed user key; default: least busy technician with the skills
    start: str | None = None  # preferred local start "HH:MM"
    minutes: int | None = None  # default: the category's duration


@dataclass(frozen=True)
class Step:
    to: str
    by: str | None = None  # "staff", "admin", "tech", "customer"; default per move
    reason: str | None = None
    note: str | None = None


@dataclass(frozen=True)
class Est:
    """Estimate versions in order: APPROVED, REJECTED, AWAITING (sent, no decision yet) or
    DRAFT (last only). Each newly sent version supersedes the previous one."""

    outcomes: tuple[str, ...]
    lines: tuple[tuple[str, int], ...] = ()  # (inventory item code, quantity)
    labor_minutes: int = 90
    after: str = "SCHEDULED"  # the estimate is made after this move


@dataclass(frozen=True)
class Note:
    by: str
    body: str
    visibility: str = "PUBLIC"
    after: str = "SUBMITTED"


@dataclass(frozen=True)
class Answer:
    """Phase 14: the customer's answer to the last planned visit. CANNOT_ATTEND asks for a
    new window `day` working days from today, local `start`-`end`."""

    response: str  # CONFIRMED | CANNOT_ATTEND
    day: int | None = None
    start: str | None = None
    end: str | None = None
    comment: str | None = None


@dataclass(frozen=True)
class Scenario:
    key: str
    org: str
    prop: str
    category: str
    title: str
    description: str
    priority: str
    created: Ago | Used
    path: tuple[str | Step, ...] = ()
    visits: tuple[Visit, ...] = ()
    asset: str | None = None
    estimate: Est | None = None
    materials: tuple[tuple[str, int], ...] = ()
    notes: tuple[Note, ...] = ()
    request_photo: bool = False
    feedback: tuple[int, str] | None = None
    preferred_like: str | None = None  # preferred window = first visit of that scenario
    answer: Answer | None = None  # the customer's answer to the planned visit (phase 14)


TRIAGED = ("TRIAGED",)
SCHEDULED = (*TRIAGED, "SCHEDULED")
ACCEPTED = (*SCHEDULED, "ACCEPTED")
IN_PROGRESS = (*ACCEPTED, "IN_PROGRESS")
COMPLETED = (*IN_PROGRESS, "COMPLETED")
CLOSED = (*COMPLETED, "CLOSED")

A, B = "alatoo", "issyk"
ELEC, AC, PLUMB, HEATER, DOOR = (
    "Electrical repair",
    "Air conditioning service",
    "Plumbing repair",
    "Water heater service",
    "Door and window repair",
)
EV_INSPECT, EV_REPAIR, FIRE = "Elevator inspection", "Elevator repair", "Fire alarm check"

SCENARIOS: tuple[Scenario, ...] = (
    # --- Ala-Too: requests used in the demo video (docs/DEMO.md) ---------------------------
    Scenario(
        "video-triaged",
        A,
        "prop_a_office",
        ELEC,
        "Sockets in the meeting room have no power",
        "All four wall sockets in meeting room 3 stopped working this morning. "
        "The lights still work.",
        "NORMAL",
        Used(2),
        TRIAGED,
        asset="asset_a_panel",
        notes=(
            Note("customer", "We need the room for a client meeting on Friday."),
            Note("staff", "Probably the RCD of group 4.", "INTERNAL", "TRIAGED"),
        ),
    ),
    Scenario(
        "video-tech-today",
        A,
        "prop_a_office",
        AC,
        "Conference room AC blows warm air",
        "The conference room air conditioner runs but the air is warm even on the coldest setting.",
        "NORMAL",
        Used(3),
        SCHEDULED,
        visits=(Visit("today", tech="tech_a"),),
        asset="asset_a_ac_2",
        request_photo=True,
    ),
    Scenario(
        "video-estimate",
        A,
        "prop_a_cafe",
        HEATER,
        "Kitchen water heater does not heat",
        "The 100 L water heater in the kitchen stays cold; the indicator lamp is on. "
        "We wash dishes with a kettle now.",
        "NORMAL",
        Ago(2, "10:30"),
        ACCEPTED,
        visits=(Visit(2, tech="tech_a4"),),
        asset="asset_a_heater_cafe",
        estimate=Est(("AWAITING",), (("PL-ELEM", 1),), labor_minutes=120, after="ACCEPTED"),
    ),
    # Phase 14: customer visit confirmation (docs/DEMO.md, "Customer visit confirmation").
    Scenario(
        "video-visit-confirmed",
        A,
        "prop_a_office",
        DOOR,
        "Office entrance door does not close",
        "The glass entrance door of the office stays half open; the door closer seems "
        "broken and the door slams in the wind.",
        "NORMAL",
        Used(2),
        SCHEDULED,
        visits=(Visit(1, start="10:00"),),
        answer=Answer("CONFIRMED"),
    ),
    Scenario(
        "video-visit-reschedule",
        A,
        "prop_a_cafe",
        PLUMB,
        "Cafe sink drains very slowly",
        "The big sink in the cafe kitchen drains very slowly since Monday; the water stays "
        "for ten minutes after washing.",
        "NORMAL",
        Used(3),
        SCHEDULED,
        visits=(Visit(1, start="09:00"),),
        answer=Answer(
            "CANNOT_ATTEND",
            day=2,
            start="14:00",
            end="17:00",
            comment="The cafe opens at 11:00 and the morning staff has no key. "
            "Any afternoon works.",
        ),
    ),
    Scenario(
        "a-conflict-visit",
        A,
        "prop_a_school",
        ELEC,
        "Classroom 7 light switch is sparking",
        "The light switch next to the door of classroom 7 sparks when it is turned on.",
        "HIGH",
        Used(4),
        SCHEDULED,
        visits=(Visit(2, tech="tech_a", start="11:00"),),
    ),
    Scenario(
        "a-conflict-candidate",
        A,
        "prop_a_school",
        ELEC,
        "Corridor lights flicker on the second floor",
        "Ceiling lights in the second-floor corridor flicker all day. Please come at the "
        "same time as the classroom 7 visit.",
        "NORMAL",
        Used(3),
        TRIAGED,
        preferred_like="a-conflict-visit",
    ),
    # --- Ala-Too: SUBMITTED -----------------------------------------------------------------
    Scenario(
        "a-submitted-overdue",
        A,
        "prop_a_office",
        ELEC,
        "Breaker trips every hour in the server room",
        "The breaker of the server room line trips roughly every hour and the UPS takes "
        "over. Risk of losing the servers.",
        "HIGH",
        Used(11),
        asset="asset_a_panel",
        request_photo=True,
        notes=(Note("customer", "Still happening, please hurry."),),
    ),
    Scenario(
        "a-submitted-at-risk",
        A,
        "prop_a_hostel",
        PLUMB,
        "Water leaking through the ceiling of room 12",
        "Water drips from the ceiling of room 12, probably from the bathroom above. "
        "We moved the guests out.",
        "HIGH",
        Used(7),
        request_photo=True,
    ),
    Scenario(
        "a-submitted-low",
        A,
        "prop_a_school",
        DOOR,
        "Entrance door closes too slowly",
        "The main entrance door takes almost a minute to close and lets cold air in.",
        "LOW",
        Used(1),
        asset="asset_a_doors_school",
    ),
    Scenario(
        "a-submitted-clinic-ac",
        A,
        "prop_a_clinic",
        AC,
        "Reception air conditioner smells of mould",
        "Patients complain about a musty smell when the reception air conditioner runs.",
        "NORMAL",
        Used(4),
        asset="asset_a_ac_clinic_new",
    ),
    Scenario(
        "a-submitted-warehouse",
        A,
        "prop_a_warehouse",
        ELEC,
        "Two LED lamps flicker above the loading gate",
        "Two of the LED lamps above loading gate 2 flicker and one is completely dark.",
        "NORMAL",
        Used(2),
    ),
    # --- Ala-Too: TRIAGED --------------------------------------------------------------------
    Scenario(
        "a-triaged-overdue",
        A,
        "prop_a_cafe",
        PLUMB,
        "Drain in the kitchen sink is blocked",
        "The double kitchen sink drains very slowly and smells. Plunger did not help.",
        "NORMAL",
        Used(30),
        TRIAGED,
    ),
    Scenario(
        "a-triaged-hinges",
        A,
        "prop_a_hostel",
        DOOR,
        "Wardrobe hinges broken in room 4",
        "Both hinges of the wardrobe door in room 4 are torn out of the panel.",
        "LOW",
        Used(10),
        TRIAGED,
    ),
    Scenario(
        "a-triaged-declined",
        A,
        "prop_a_office",
        AC,
        "Server room AC shows error E4",
        "The server room air conditioner shows error E4 and switches off every few hours.",
        "NORMAL",
        Used(5),
        (*SCHEDULED, Step("TRIAGED", "tech", "I do not have the vacuum pump this week.")),
        visits=(Visit(3, tech="tech_a4"),),
        asset="asset_a_ac_1",
    ),
    # --- Ala-Too: SCHEDULED ------------------------------------------------------------------
    Scenario(
        "a-scheduled-at-risk",
        A,
        "prop_a_school",
        HEATER,
        "Gym showers have no hot water",
        "The 200 L water heater for the gym showers is cold since Monday.",
        "NORMAL",
        Used(20),
        SCHEDULED,
        visits=(Visit(1),),
        asset="asset_a_boiler_school",
    ),
    Scenario(
        "a-scheduled-gate-lock",
        A,
        "prop_a_warehouse",
        DOOR,
        "Gate 2 lock is jammed",
        "The mortise lock of the side door at gate 2 is jammed; the key turns only halfway.",
        "LOW",
        Ago(1, "15:00"),
        SCHEDULED,
        visits=(Visit(3, tech="tech_a3"),),
        estimate=Est(("REJECTED",), (("CR-LOCK", 1),), labor_minutes=60),
    ),
    # --- Ala-Too: ACCEPTED -------------------------------------------------------------------
    Scenario(
        "a-accepted-clinic-socket",
        A,
        "prop_a_clinic",
        ELEC,
        "Socket behind the reception desk is loose",
        "The double socket behind the reception desk is loose in the wall and sparks "
        "when a plug is inserted.",
        "NORMAL",
        Used(12),
        ACCEPTED,
        visits=(Visit(1),),
    ),
    Scenario(
        "a-accepted-hostel-tap",
        A,
        "prop_a_hostel",
        PLUMB,
        "Shower tap drips in the shared bathroom",
        "The shower mixer in the shared bathroom on floor 2 drips all the time.",
        "LOW",
        Used(6),
        ACCEPTED,
        visits=(Visit(4),),
        estimate=Est(("APPROVED",), (("PL-PIPE", 2),), labor_minutes=60),
    ),
    # --- Ala-Too: IN_PROGRESS ----------------------------------------------------------------
    Scenario(
        "a-in-progress-server-ac",
        A,
        "prop_a_office",
        AC,
        "Server room AC drips water on the floor",
        "Water drips from the indoor unit of the server room air conditioner onto the floor.",
        "NORMAL",
        Used(16),
        IN_PROGRESS,
        visits=(Visit(-1, tech="tech_a"),),
        asset="asset_a_ac_1",
        estimate=Est(("APPROVED",), (("HV-FILTER", 2),), labor_minutes=90),
        materials=(("HV-FILTER", 2),),
        notes=(
            Note("tech", "Drain pipe blocked, cleaning it now.", "INTERNAL", after="IN_PROGRESS"),
        ),
    ),
    Scenario(
        "a-in-progress-cafe-heater",
        A,
        "prop_a_cafe",
        HEATER,
        "Water heater leaks at the bottom",
        "There is a small puddle under the kitchen water heater every morning.",
        "NORMAL",
        Used(14),
        IN_PROGRESS,
        visits=(Visit(-1),),
        asset="asset_a_heater_cafe",
        materials=(("PL-PIPE", 3),),
    ),
    Scenario(
        "a-in-progress-resumed",
        A,
        "prop_a_school",
        ELEC,
        "Outdoor lights on the playground do not switch on",
        "The four lamp posts on the playground stay dark in the evening.",
        "NORMAL",
        Used(16),
        (*IN_PROGRESS, "BLOCKED", "IN_PROGRESS"),
        visits=(Visit(-1),),
        materials=(("EL-CABLE", 20),),
    ),
    # --- Ala-Too: BLOCKED --------------------------------------------------------------------
    Scenario(
        "a-blocked-compressor",
        A,
        "prop_a_cafe",
        AC,
        "Main hall AC compressor failed",
        "The cassette air conditioner in the main hall does not cool; the compressor does "
        "not start.",
        "NORMAL",
        Used(20),
        (*IN_PROGRESS, Step("BLOCKED", reason="Waiting for a new compressor from Almaty.")),
        visits=(Visit(-2),),
        asset="asset_a_ac_cafe",
        materials=(("HV-CAP", 1),),
    ),
    Scenario(
        "a-blocked-lock",
        A,
        "prop_a_warehouse",
        DOOR,
        "Office door lock broken",
        "The lock of the warehouse office door is broken; the door cannot be locked at night.",
        "LOW",
        Ago(3, "09:00"),
        (*IN_PROGRESS, "BLOCKED"),
        visits=(Visit(-1, tech="tech_a3"),),
    ),
    # --- Ala-Too: COMPLETED ------------------------------------------------------------------
    Scenario(
        "a-completed-sockets",
        A,
        "prop_a_office",
        ELEC,
        "Replace two burnt sockets in the kitchen",
        "Two sockets in the office kitchen are burnt black around the holes.",
        "NORMAL",
        Ago(3, "14:00"),
        COMPLETED,
        visits=(Visit(-1),),
        asset="asset_a_panel",
        materials=(("EL-SOCKET", 2),),
    ),
    Scenario(
        "a-completed-toilet",
        A,
        "prop_a_hostel",
        PLUMB,
        "Toilet cistern keeps running",
        "The toilet cistern in room 9 keeps running water day and night.",
        "HIGH",
        Ago(2, "09:00"),
        COMPLETED,
        visits=(Visit(-1),),
    ),
    Scenario(
        "a-completed-door-closer",
        A,
        "prop_a_school",
        DOOR,
        "Door closer of the main entrance is broken",
        "The door closer of the main entrance leaks oil and the door slams.",
        "NORMAL",
        Ago(5, "10:00"),
        COMPLETED,
        visits=(Visit(-2, tech="tech_a3"),),
        asset="asset_a_doors_school",
        materials=(("CR-CLOSER", 1),),
    ),
    # --- Ala-Too: REOPENED -------------------------------------------------------------------
    Scenario(
        "a-reopened-drain",
        A,
        "prop_a_cafe",
        PLUMB,
        "Floor drain in the kitchen overflows",
        "The floor drain in the kitchen overflows when the dishwasher empties.",
        "NORMAL",
        Ago(2, "09:30"),
        (*COMPLETED, "REOPENED"),
        visits=(Visit(-2, start="11:00"),),
    ),
    Scenario(
        "a-reopened-clinic-ac",
        A,
        "prop_a_clinic",
        AC,
        "New reception AC is noisy",
        "The new reception air conditioner rattles loudly at medium and high fan speed.",
        "HIGH",
        Ago(5, "09:30"),
        (*COMPLETED, Step("REOPENED", reason="The rattling started again after two days.")),
        visits=(Visit(-3),),
        asset="asset_a_ac_clinic_new",
        notes=(Note("customer", "Rattling again, same as before.", after="REOPENED"),),
    ),
    # --- Ala-Too: CLOSED ---------------------------------------------------------------------
    Scenario(
        "a-closed-retired-ac",
        A,
        "prop_a_clinic",
        AC,
        "Old reception AC does not cool",
        "The old reception air conditioner blows room-temperature air only.",
        "NORMAL",
        Ago(20, "10:00"),
        CLOSED,
        visits=(Visit(-18),),
        asset="asset_a_ac_clinic",
        feedback=(5, "Quick and polite, thank you."),
    ),
    Scenario(
        "a-closed-two-estimates",
        A,
        "prop_a_office",
        AC,
        "Server room AC service before summer",
        "Please do a full service of the server room air conditioner before the hot season.",
        "NORMAL",
        Ago(15, "11:00"),
        CLOSED,
        visits=(Visit(-12, tech="tech_a"),),
        asset="asset_a_ac_1",
        estimate=Est(
            ("REJECTED", "APPROVED"), (("HV-FILTER", 2), ("HV-CAP", 1)), labor_minutes=150
        ),
        materials=(("HV-FILTER", 2), ("HV-CAP", 1)),
        feedback=(4, "Good work, the first estimate was expensive."),
    ),
    Scenario(
        "a-closed-heater-element",
        A,
        "prop_a_cafe",
        HEATER,
        "Replace the heating element of the kitchen heater",
        "The water heater takes three hours to heat; the element is probably covered in scale.",
        "NORMAL",
        Ago(12, "10:00"),
        CLOSED,
        visits=(Visit(-10),),
        asset="asset_a_heater_cafe",
        estimate=Est(("APPROVED",), (("PL-ELEM", 1),), labor_minutes=120),
        materials=(("PL-ELEM", 1),),
        feedback=(5, "Hot water again, great."),
    ),
    Scenario(
        "a-closed-overdue",
        A,
        "prop_a_school",
        HEATER,
        "Gym water heater safety valve leaks",
        "The safety valve of the gym water heater drips constantly.",
        "HIGH",
        Ago(10, "10:00"),
        CLOSED,
        visits=(Visit(-6),),
        asset="asset_a_boiler_school",
        feedback=(2, "It took almost a week for an urgent problem."),
    ),
    Scenario(
        "a-closed-rework",
        A,
        "prop_a_office",
        ELEC,
        "Lights in the open space switch off by themselves",
        "Every afternoon the open-space lights go off for a few seconds.",
        "NORMAL",
        Ago(14, "10:00"),
        (
            *COMPLETED,
            "REOPENED",
            "TRIAGED",
            "SCHEDULED",
            "ACCEPTED",
            "IN_PROGRESS",
            "COMPLETED",
            "CLOSED",
        ),
        visits=(Visit(-12, tech="tech_a2"), Visit(-8, tech="tech_a")),
        asset="asset_a_panel",
        materials=(("EL-CB16", 1),),
        feedback=(3, "Needed a second visit, but now it works."),
    ),
    Scenario(
        "a-closed-by-staff",
        A,
        "prop_a_hostel",
        DOOR,
        "Room 6 door does not lock",
        "The door of room 6 does not lock; the latch does not reach the strike plate.",
        "LOW",
        Ago(8, "10:00"),
        (*COMPLETED, Step("CLOSED", "staff", "Customer confirmed by phone.")),
        visits=(Visit(-6, tech="tech_a3"),),
        materials=(("CR-LOCK", 1),),
    ),
    Scenario(
        "a-closed-warehouse-lights",
        A,
        "prop_a_warehouse",
        ELEC,
        "New lighting line for shelf row C",
        "Shelf row C is dark; please run a new cable and install LED lamps.",
        "NORMAL",
        Ago(9, "09:00"),
        CLOSED,
        visits=(Visit(-7),),
        estimate=Est(("APPROVED",), (("EL-CABLE", 15), ("EL-LED", 4)), labor_minutes=180),
        materials=(("EL-CABLE", 15), ("EL-LED", 4)),
        feedback=(5, "Bright and tidy, thanks."),
    ),
    Scenario(
        "a-closed-ac-cleaning",
        A,
        "prop_a_office",
        AC,
        "Clean the conference room AC filters",
        "Routine cleaning of the conference room air conditioner filters, please.",
        "LOW",
        Ago(25, "10:00"),
        CLOSED,
        visits=(Visit(-22),),
        asset="asset_a_ac_2",
    ),
    # --- Ala-Too: CANCELED -------------------------------------------------------------------
    Scenario(
        "a-canceled-by-customer",
        A,
        "prop_a_hostel",
        ELEC,
        "Bedside lamp does not work",
        "The bedside lamp in room 2 does not switch on (sorry, it was the bulb).",
        "LOW",
        Used(12),
        (Step("CANCELED", "customer"),),
    ),
    Scenario(
        "a-canceled-duplicate",
        A,
        "prop_a_cafe",
        PLUMB,
        "Kitchen sink drain blocked again",
        "Kitchen sink drain is blocked; same as the request from yesterday.",
        "NORMAL",
        Ago(6, "15:00"),
        (*TRIAGED, Step("CANCELED", reason="Duplicate of the kitchen drain request.")),
    ),
    Scenario(
        "a-canceled-scheduled",
        A,
        "prop_a_clinic",
        ELEC,
        "Install an extra socket in the cabinet",
        "Please install one extra double socket in doctor's cabinet 3.",
        "LOW",
        Ago(4, "10:00"),
        (*SCHEDULED, Step("CANCELED", reason="The clinic postponed the renovation.")),
        visits=(Visit(2),),
    ),
    # --- Issyk-Kul ---------------------------------------------------------------------------
    Scenario(
        "b-submitted-overdue",
        B,
        "prop_b_resort",
        EV_REPAIR,
        "Service elevator stops between floors",
        "The service elevator stopped between floors 2 and 3 twice today. Staff use the "
        "stairs with laundry carts.",
        "HIGH",
        Used(9.5),
        asset="asset_b_elevator_2",
        request_photo=True,
    ),
    Scenario(
        "b-submitted-smoke",
        B,
        "prop_b_mall",
        FIRE,
        "Smoke detector beeps in corridor B",
        "A smoke detector in corridor B beeps every minute; maybe the battery.",
        "NORMAL",
        Used(3),
        asset="asset_b_alarm_mall",
    ),
    Scenario(
        "b-triaged-at-risk",
        B,
        "prop_b_apartments",
        EV_INSPECT,
        "Elevator inspection before the season",
        "Please inspect the entrance 1 elevator before the tourist season starts.",
        "LOW",
        Used(40),
        TRIAGED,
        asset="asset_b_elevator_karakol",
    ),
    Scenario(
        "b-triaged-guest-house",
        B,
        "prop_b_hotel",
        FIRE,
        "Annual fire alarm test at the guest house",
        "The yearly fire alarm test is due; the owner is on site every day.",
        "NORMAL",
        Used(5),
        TRIAGED,
    ),
    Scenario(
        "b-scheduled-resort-alarm",
        B,
        "prop_b_resort",
        FIRE,
        "Fire alarm panel shows a fault",
        "The fire alarm panel in building A shows 'line 3 fault' since this morning.",
        "NORMAL",
        Used(8),
        SCHEDULED,
        visits=(Visit(1),),
        asset="asset_b_alarm_resort",
    ),
    Scenario(
        "b-scheduled-inspection",
        B,
        "prop_b_apartments",
        EV_INSPECT,
        "Quarterly elevator inspection",
        "Quarterly safety inspection of the entrance 1 elevator.",
        "LOW",
        Ago(1, "10:00"),
        SCHEDULED,
        visits=(Visit(2),),
        asset="asset_b_elevator_karakol",
        estimate=Est(("DRAFT",), (("EV-OIL", 2),), labor_minutes=180),
    ),
    Scenario(
        "b-accepted-mall-alarm",
        B,
        "prop_b_mall",
        FIRE,
        "Replace old smoke detectors in the food court",
        "Six smoke detectors in the food court are older than ten years.",
        "NORMAL",
        Ago(2, "10:00"),
        ACCEPTED,
        visits=(Visit(1),),
        asset="asset_b_alarm_mall",
        estimate=Est(("APPROVED",), (("FA-SMOKE", 6),), labor_minutes=120),
    ),
    Scenario(
        "b-in-progress-elevator",
        B,
        "prop_b_resort",
        EV_REPAIR,
        "Passenger elevator doors open slowly",
        "The doors of passenger elevator 1 open and close very slowly and sometimes stop.",
        "NORMAL",
        Used(14),
        IN_PROGRESS,
        visits=(Visit(-1),),
        asset="asset_b_elevator_1",
        materials=(("EV-OIL", 2),),
    ),
    Scenario(
        "b-blocked-control-board",
        B,
        "prop_b_resort",
        EV_REPAIR,
        "Service elevator call button dead on floor 4",
        "The call button of the service elevator on floor 4 does not react.",
        "NORMAL",
        Used(20),
        (*IN_PROGRESS, Step("BLOCKED", reason="Waiting for a new control board.")),
        visits=(Visit(-2),),
        asset="asset_b_elevator_2",
        materials=(("EV-BUTTON", 1),),
    ),
    Scenario(
        "b-completed-battery",
        B,
        "prop_b_hotel",
        FIRE,
        "Fire alarm backup battery warning",
        "The fire alarm panel at the guest house shows a backup battery warning.",
        "NORMAL",
        Ago(3, "11:00"),
        COMPLETED,
        visits=(Visit(-1),),
        materials=(("FA-BATT", 1),),
    ),
    Scenario(
        "b-completed-inspection",
        B,
        "prop_b_apartments",
        EV_INSPECT,
        "Monthly elevator inspection",
        "Monthly safety inspection of the entrance 1 elevator.",
        "LOW",
        Ago(4, "10:00"),
        COMPLETED,
        visits=(Visit(-2),),
        asset="asset_b_elevator_karakol",
    ),
    Scenario(
        "b-reopened-false-alarm",
        B,
        "prop_b_mall",
        FIRE,
        "False fire alarms at night",
        "The fire alarm goes off at night without smoke, twice this week.",
        "HIGH",
        Ago(6, "10:00"),
        (*COMPLETED, "REOPENED"),
        visits=(Visit(-4),),
        asset="asset_b_alarm_mall",
    ),
    Scenario(
        "b-closed-inspection",
        B,
        "prop_b_resort",
        EV_INSPECT,
        "Passenger elevator yearly inspection",
        "Yearly safety inspection of passenger elevator 1 with the certificate.",
        "NORMAL",
        Ago(18, "10:00"),
        CLOSED,
        visits=(Visit(-16),),
        asset="asset_b_elevator_1",
        feedback=(5, "Certificate received, thank you."),
    ),
    Scenario(
        "b-closed-detectors",
        B,
        "prop_b_resort",
        FIRE,
        "Replace three smoke detectors in building A",
        "Three smoke detectors in building A failed the self-test.",
        "NORMAL",
        Ago(11, "10:00"),
        CLOSED,
        visits=(Visit(-9),),
        asset="asset_b_alarm_resort",
        estimate=Est(("APPROVED",), (("FA-SMOKE", 3),), labor_minutes=60),
        materials=(("FA-SMOKE", 3),),
        feedback=(4, "Fine."),
    ),
    Scenario(
        "b-closed-rope",
        B,
        "prop_b_apartments",
        EV_REPAIR,
        "Elevator rope wear found at inspection",
        "The inspection found worn ropes on the entrance 1 elevator; replace before use.",
        "HIGH",
        Ago(9, "10:00"),
        CLOSED,
        visits=(Visit(-6),),
        asset="asset_b_elevator_karakol",
        estimate=Est(("REJECTED", "APPROVED"), (("EV-ROPE", 10),), labor_minutes=240),
        materials=(("EV-ROPE", 10),),
        feedback=(3, "Expensive, but safe now."),
    ),
    Scenario(
        "b-closed-guest-house",
        B,
        "prop_b_hotel",
        FIRE,
        "Smoke detector in the kitchen is too sensitive",
        "The kitchen smoke detector triggers whenever we cook breakfast.",
        "LOW",
        Ago(7, "10:00"),
        CLOSED,
        visits=(Visit(-5),),
        feedback=(5, "Moved to a better place, no false alarms."),
    ),
    Scenario(
        "b-canceled-by-staff",
        B,
        "prop_b_resort",
        EV_INSPECT,
        "Inspection of the service elevator",
        "Please inspect the service elevator; the customer asked by phone.",
        "NORMAL",
        Ago(3, "10:00"),
        (Step("CANCELED", "staff", "Already covered by the yearly inspection."),),
        asset="asset_b_elevator_2",
    ),
)
