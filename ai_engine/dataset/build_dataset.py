"""
Builds the SAMPLE (synthetic) training dataset for the complaint analyzer.

IMPORTANT: every row produced by this script is synthetic. It was written for this
project to bootstrap the models before real institutional complaints exist. It is not
real student data. See DATASET.md for the labelling rubric and licence.

How a row is produced
---------------------
1. An "issue" is a distinct real-world problem (e.g. "projector not working") with a
   category, a base severity (1 = minor, 2 = moderate, 3 = serious) and a safety flag.
   Each issue has several hand-written phrasings.
2. A phrasing is combined with a location and optional context modifiers describing
   scope (how many people are affected), academic impact, duration and tone.
3. The priority label is computed from a documented rubric:
       score = 2 * base_severity + scope + impact + duration
       safety issue          -> HIGH
       score >= 6            -> HIGH
       3 <= score <= 5       -> MEDIUM
       score <= 2            -> LOW
   So the label depends on the meaning of the whole complaint (what broke, how many
   people it hurts, what it blocks, how long it has lasted), not on one keyword.
4. A small share of rows get realistic typos so the model sees noisy input.

Every row keeps its `issue_id`, which training uses for a *grouped* train/test split:
issues used for testing never appear in training, so the evaluation measures
generalisation to unseen problems rather than memorised templates.

Run:  python ai_engine/dataset/build_dataset.py
"""
import csv
import random
from pathlib import Path

SEED = 42
VARIANTS_PER_PHRASING = 6
OUT = Path(__file__).with_name("complaints_dataset.csv")

LOC = {
    "Infrastructure": ["in the main building", "near the staircase of Block B", "in the corridor on the second floor",
                       "at the college entrance", "in the hostel block", "near the auditorium", "in the parking area"],
    "Electrical": ["in classroom 204", "in the hostel room 112", "in the seminar hall", "in the staff room",
                   "in the corridor of Block A", "in the chemistry lab", "in the reading hall"],
    "Water Supply": ["in the boys hostel", "on the third floor washroom", "near the canteen", "in the girls hostel",
                     "in the main building", "in Block C", "at the drinking water point near the library"],
    "Computer Laboratory": ["in computer lab 2", "in the programming lab", "in the AI and ML lab", "in lab 305",
                            "in the networking lab", "in the project lab"],
    "Classroom": ["in classroom 101", "in room 208", "in the lecture hall", "in the tutorial room",
                  "in the drawing hall", "in classroom 310"],
    "Canteen": ["in the college canteen", "at the hostel mess", "at the snacks counter", "in the cafeteria"],
    "Sanitation": ["in the ground floor washroom", "in the hostel bathrooms", "near the canteen", "behind Block B",
                   "in the girls washroom on the first floor", "around the dustbins near the gate"],
    "Library": ["in the central library", "in the library reading room", "at the library issue counter",
                "in the digital library section", "in the reference section"],
    "Internet / Network": ["in the hostel", "in the library", "across the campus", "in computer lab 1",
                           "in the admin block", "in the classrooms of Block A"],
    "Transportation": ["on bus route 4", "on the city route bus", "at the bus stop near the gate",
                       "on the morning college bus", "on the evening return bus", "on route 7"],
    "Other": ["", "", "in the administrative office", "at the accounts section", "in the hostel", "on the college portal"],
}

# (issue_id, base_severity, safety, [phrasings])  -- {loc} is replaced by a location
ISSUES = {
    "Infrastructure": [
        ("inf01", 3, True, ["The ceiling plaster is falling {loc} and it can hit someone",
                            "Large cracks have appeared in the wall {loc} and pieces are coming off",
                            "A part of the false ceiling collapsed {loc}"]),
        ("inf02", 3, True, ["The staircase railing is broken {loc} and students can fall",
                            "The handrail of the stairs is loose and shaking {loc}",
                            "Railing on the balcony is damaged {loc}, it is dangerous"]),
        ("inf03", 2, False, ["The main door lock is broken {loc}", "The door of the room does not close properly {loc}",
                             "The door hinge is broken and the door is hanging {loc}"]),
        ("inf04", 1, False, ["The wall paint is peeling off {loc}", "The walls look dirty and need repainting {loc}",
                             "There are stains on the wall {loc} that look bad"]),
        ("inf05", 2, False, ["Rain water is leaking through the roof {loc}", "The roof leaks whenever it rains {loc}",
                             "Water seepage from the terrace is dripping {loc}"]),
        ("inf06", 2, False, ["The lift is not working {loc}", "The elevator stops between floors {loc}",
                             "Lift has been out of order {loc}"]),
        ("inf07", 1, False, ["The notice board glass is broken {loc}", "The name plate of the department fell down {loc}",
                             "The signboard is damaged {loc}"]),
        ("inf08", 2, False, ["Floor tiles are broken and uneven {loc}", "Several tiles are cracked and loose {loc}",
                             "The flooring is damaged {loc} and people trip"]),
        ("inf09", 2, True, ["The window glass is shattered {loc} and sharp pieces are lying around",
                            "A broken window pane is about to fall {loc}"]),
        ("inf10", 1, False, ["The benches in the garden are broken {loc}", "Seating area outside is damaged {loc}",
                             "The waiting area chairs are rusted {loc}"]),
        ("inf11", 2, False, ["The ramp for wheelchair users is blocked {loc}",
                             "There is no proper ramp access {loc} for disabled students"]),
        ("inf12", 3, True, ["The compound wall is about to collapse {loc}",
                            "A tree branch is hanging dangerously over the path {loc}"]),
    ],
    "Electrical": [
        ("ele01", 3, True, ["There are sparks coming from the switch board {loc}",
                            "Live wires are hanging open {loc} and anyone can touch them",
                            "I got an electric shock from the switch {loc}"]),
        ("ele02", 3, True, ["There is a burning smell from the electrical panel {loc}",
                            "Smoke came out of the socket {loc}", "The distribution board is overheating {loc}"]),
        ("ele03", 2, False, ["The fans are not working {loc}", "Ceiling fan stopped working {loc}",
                             "The fan makes noise and runs very slowly {loc}"]),
        ("ele04", 2, False, ["The tube lights are not working {loc}", "Lights keep flickering {loc}",
                             "Half of the lights are fused {loc}"]),
        ("ele05", 2, False, ["There is frequent power cut {loc}", "Electricity keeps going off {loc}",
                             "No power supply {loc} since morning"]),
        ("ele06", 1, False, ["One plug point is not working {loc}", "The charging socket near my bench is dead {loc}",
                             "A switch is loose {loc}"]),
        ("ele07", 2, False, ["The air conditioner is not cooling {loc}", "The AC is leaking water and not working {loc}",
                             "Air conditioning has stopped {loc}"]),
        ("ele08", 2, False, ["The generator backup does not start during power cuts {loc}",
                             "UPS is not working {loc}, everything shuts down when power goes"]),
        ("ele09", 1, False, ["The corridor light stays on all day {loc}", "Lights are left on all night {loc} wasting power"]),
        ("ele10", 3, True, ["Water is leaking onto the electrical wiring {loc}",
                            "The meter box is wet and sparking {loc}"]),
        ("ele11", 2, False, ["The street lights on campus are not working {loc}",
                             "It is completely dark {loc} at night because the lamp posts are off"]),
    ],
    "Water Supply": [
        ("wat01", 2, False, ["There is no water supply {loc}", "Taps are dry {loc} since morning",
                             "Water is not coming {loc}"]),
        ("wat02", 3, False, ["Drinking water is contaminated and smells bad {loc}",
                             "The drinking water looks muddy {loc} and students are falling sick",
                             "Water from the cooler tastes bad and has worms {loc}"]),
        ("wat03", 2, False, ["The water cooler is not working {loc}", "The RO purifier is out of order {loc}",
                             "Water cooler gives hot water {loc}"]),
        ("wat04", 1, False, ["A tap is dripping continuously {loc}", "The tap is leaking slowly {loc}",
                             "Small leakage from a tap {loc}"]),
        ("wat05", 2, False, ["A water pipe has burst {loc}", "There is heavy leakage from the main pipeline {loc}",
                             "Water is flowing out from a broken pipe {loc}"]),
        ("wat06", 2, False, ["The overhead tank overflows every day {loc}",
                             "Water tank overflows and wastes water {loc}"]),
        ("wat07", 2, False, ["Very low water pressure {loc}", "Water comes very slowly from the taps {loc}"]),
        ("wat08", 2, False, ["No hot water in the bathrooms {loc}", "The geyser is not working {loc}"]),
        ("wat09", 1, False, ["The water tank has not been cleaned for months {loc}",
                             "Water tank needs cleaning {loc}"]),
        ("wat10", 2, False, ["The water motor is not switched on regularly {loc}",
                             "The pump is broken so the tank is empty {loc}"]),
    ],
    "Computer Laboratory": [
        ("lab01", 2, False, ["Many computers are not starting {loc}", "Most systems do not boot {loc}",
                             "The PCs show a blue screen and restart {loc}"]),
        ("lab02", 2, False, ["The required software is not installed {loc}",
                             "Python and VS Code are not installed {loc}", "MATLAB license has expired {loc}"]),
        ("lab03", 1, False, ["The mouse is not working on my system {loc}", "Keyboard keys are missing {loc}",
                             "One monitor has a line on the screen {loc}"]),
        ("lab04", 2, False, ["Computers are infected with a virus {loc}", "Systems are very slow because of malware {loc}",
                             "Antivirus has expired on lab computers {loc}"]),
        ("lab05", 2, False, ["The lab printer is not working {loc}", "The printer jams every time {loc}"]),
        ("lab06", 1, False, ["Lab chairs are uncomfortable and broken {loc}",
                             "Some computer tables are wobbly {loc}"]),
        ("lab07", 2, False, ["Not enough working computers {loc}, three students share one system",
                             "Only half the computers work {loc} so students cannot practice"]),
        ("lab08", 2, False, ["The lab server is down {loc}", "Cannot login to lab accounts {loc}, the domain server fails"]),
        ("lab09", 1, False, ["The lab is not opened on time {loc}", "Lab assistant is not available {loc} in the afternoon"]),
        ("lab10", 2, False, ["Students are unable to save their work {loc} because the disk is full",
                             "Files get deleted automatically from lab systems {loc}"]),
        ("lab11", 2, False, ["Arduino kits and sensors are missing or damaged {loc}",
                             "GPU machines are not available {loc} for deep learning practicals"]),
    ],
    "Classroom": [
        ("cls01", 2, False, ["The projector is not working {loc}", "Projector display is very dim and blurry {loc}",
                             "The projector shows no signal {loc}"]),
        ("cls02", 1, False, ["The whiteboard is very old and does not erase {loc}",
                             "There are no markers or duster {loc}", "The blackboard surface is worn out {loc}"]),
        ("cls03", 2, False, ["There are not enough benches {loc}, students are standing",
                             "Benches are broken {loc} and students cannot sit"]),
        ("cls04", 1, False, ["The classroom is not cleaned before lectures {loc}",
                             "Dust and paper lying everywhere {loc}"]),
        ("cls05", 2, False, ["The microphone and speakers do not work {loc}",
                             "Students at the back cannot hear the lecture {loc} because the sound system fails"]),
        ("cls06", 1, False, ["The curtains are torn {loc} and sunlight falls on the board",
                             "The windows cannot be opened {loc} and it is stuffy"]),
        ("cls07", 2, False, ["The smart board is not working {loc}", "The interactive panel touch is not responding {loc}"]),
        ("cls08", 1, False, ["The classroom clock is not working {loc}", "The room number board is missing {loc}"]),
        ("cls09", 2, False, ["The classroom is always locked {loc} when lectures are scheduled",
                             "Two classes are scheduled in the same room {loc} at the same time"]),
        ("cls10", 1, False, ["The teacher's desk drawer is broken {loc}", "The podium is shaky {loc}"]),
    ],
    "Canteen": [
        ("can01", 3, False, ["Found an insect in the food served {loc}", "The food served {loc} was stale and smelly",
                             "Several students got food poisoning after eating {loc}"]),
        ("can02", 2, False, ["The kitchen is very unhygienic {loc}", "Utensils are not washed properly {loc}",
                             "Cockroaches seen in the kitchen {loc}"]),
        ("can03", 1, False, ["Food prices are too high {loc}", "Prices increased without notice {loc}"]),
        ("can04", 1, False, ["Food quality and taste is poor {loc}", "The same menu is served every day {loc}"]),
        ("can05", 1, False, ["Staff behaviour is rude {loc}", "The counter staff do not give proper change {loc}"]),
        ("can06", 2, False, ["No drinking water available {loc}", "There are no clean plates and glasses {loc}"]),
        ("can07", 1, False, ["Seating space is not enough {loc}", "Tables are always dirty {loc}"]),
        ("can08", 1, False, ["The canteen closes before the timing displayed {loc}",
                             "Long queue and very slow service {loc}"]),
        ("can09", 3, True, ["The gas cylinder is leaking {loc}", "There is a strong smell of gas {loc}"]),
        ("can10", 2, False, ["Expired packaged food is being sold {loc}", "Cold drinks sold {loc} are past expiry date"]),
    ],
    "Sanitation": [
        ("san01", 2, False, ["The washrooms are extremely dirty {loc}", "Toilets are not cleaned regularly {loc}",
                             "The washroom stinks badly {loc}"]),
        ("san02", 2, False, ["The toilet is blocked and overflowing {loc}", "Drainage is choked {loc} and dirty water is spreading",
                             "Sewage water is overflowing {loc}"]),
        ("san03", 1, False, ["Dustbins are not emptied {loc}", "Garbage is piling up {loc}",
                             "There are no dustbins {loc}"]),
        ("san04", 1, False, ["No soap or hand wash {loc}", "Tissue and hand wash are never refilled {loc}"]),
        ("san05", 2, False, ["Mosquito breeding due to stagnant water {loc}", "Stagnant water and mosquitoes {loc}",
                             "There is a lot of mosquitoes because of the open drain {loc}"]),
        ("san06", 1, False, ["The flush is not working {loc}", "The washroom door latch is broken {loc}"]),
        ("san07", 2, False, ["Sanitary napkin vending machine is empty {loc}",
                             "There is no sanitary waste disposal bin {loc}"]),
        ("san08", 2, False, ["Stray dogs roam {loc} near the garbage", "Rats are seen {loc} because of garbage"]),
        ("san09", 1, False, ["Bad smell from the drain {loc}", "Foul smell is coming {loc}"]),
        ("san10", 2, False, ["The washrooms have no water for flushing {loc}",
                             "Washroom taps are dry so toilets cannot be used {loc}"]),
    ],
    "Library": [
        ("lib01", 1, False, ["Required textbooks are not available {loc}", "Only two copies of the reference book are available {loc}",
                             "The latest edition of the book is not available {loc}"]),
        ("lib02", 1, False, ["The library closes too early {loc}", "Library timing should be extended during exams {loc}"]),
        ("lib03", 2, False, ["The book issue system is not working {loc}", "Library software is down {loc} and books cannot be issued",
                             "Barcode scanner at the counter is not working {loc}"]),
        ("lib04", 1, False, ["It is very noisy {loc}", "People talk loudly {loc} and disturb others"]),
        ("lib05", 1, False, ["Late fine was charged wrongly {loc}", "My returned book is still shown as issued {loc}"]),
        ("lib06", 2, False, ["E-journal and digital library access is not working {loc}",
                             "Cannot access IEEE and Springer papers {loc}, the subscription seems expired"]),
        ("lib07", 1, False, ["Books are torn and pages are missing {loc}", "Books are not arranged properly on the shelves {loc}"]),
        ("lib08", 1, False, ["Not enough seats {loc}", "Reading tables are occupied by bags {loc}"]),
        ("lib09", 1, False, ["Library card has not been issued yet {loc}", "New students have not got library membership {loc}"]),
        ("lib10", 2, False, ["Question papers of previous years are missing {loc}",
                             "The previous year question paper collection is not updated {loc}"]),
    ],
    "Internet / Network": [
        ("net01", 2, False, ["The WiFi is not working {loc}", "No internet connectivity {loc}",
                             "WiFi is connected but no internet {loc}"]),
        ("net02", 1, False, ["Internet speed is very slow {loc}", "WiFi is too slow to open websites {loc}",
                             "Network keeps disconnecting {loc}"]),
        ("net03", 1, False, ["I forgot my WiFi password and cannot login {loc}", "My device is not registered for WiFi {loc}",
                             "WiFi login portal does not accept my credentials {loc}"]),
        ("net04", 2, False, ["The college ERP portal is down {loc}", "Unable to access the student portal {loc}",
                             "The LMS website is not opening {loc}"]),
        ("net05", 2, False, ["Online exam portal is not loading {loc}", "The online test link is not working {loc}"]),
        ("net06", 1, False, ["Useful educational websites are blocked {loc}", "GitHub and Stack Overflow are blocked by the firewall {loc}"]),
        ("net07", 2, False, ["The LAN cable port is not working {loc}", "Ethernet ports are dead {loc}"]),
        ("net08", 1, False, ["WiFi signal is weak {loc}", "Router range does not reach {loc}"]),
        ("net09", 2, False, ["College email account is not working {loc}", "Cannot receive OTP or email on college ID {loc}"]),
        ("net10", 2, False, ["The video conference system for online classes fails {loc}",
                             "Online lectures keep freezing {loc} due to network problems"]),
    ],
    "Transportation": [
        ("tra01", 1, False, ["The college bus is always late {loc}", "Bus arrives 30 minutes late {loc}",
                             "Bus timing is not followed {loc}"]),
        ("tra02", 3, True, ["The bus driver drives rashly {loc}", "The driver was using the phone while driving {loc}",
                            "Bus brakes are not working properly {loc}"]),
        ("tra03", 2, False, ["The bus is overcrowded {loc}", "Students have to stand on the footboard {loc}",
                             "Not enough seats in the bus {loc}"]),
        ("tra04", 2, False, ["The bus broke down {loc}", "The bus did not come today {loc}",
                             "Bus service was cancelled without informing {loc}"]),
        ("tra05", 1, False, ["Bus pass has not been issued {loc}", "Transport fee receipt not received {loc}"]),
        ("tra06", 1, False, ["Bus seats are torn {loc}", "Windows of the bus do not close {loc}"]),
        ("tra07", 1, False, ["Need a new bus stop {loc}", "Please change the route to cover our area {loc}"]),
        ("tra08", 2, False, ["The bus conductor misbehaves with students {loc}", "Girls feel unsafe due to comments {loc}"]),
        ("tra09", 3, True, ["The bus has no first aid kit or fire extinguisher {loc}",
                            "Emergency door of the bus is jammed {loc}"]),
        ("tra10", 1, False, ["Parking space for two wheelers is not enough {loc}", "Bicycles are parked randomly {loc}"]),
    ],
    "Other": [
        ("oth01", 3, True, ["Seniors are ragging junior students {loc}", "I am being harassed and threatened by some students {loc}",
                            "A group of students bullies freshers {loc}"]),
        ("oth02", 1, False, ["My ID card has not been issued {loc}", "Need a duplicate identity card {loc}"]),
        ("oth03", 2, False, ["Scholarship amount has not been credited {loc}", "My scholarship form is pending for months {loc}"]),
        ("oth04", 2, False, ["My exam result shows wrong marks {loc}", "Marks are missing in the result {loc}",
                             "Hall ticket has wrong details {loc}"]),
        ("oth05", 1, False, ["Fee receipt has not been given {loc}", "Fee payment is not reflected {loc}"]),
        ("oth06", 1, False, ["Lost my bag and need help {loc}", "Lost and found section is not helpful {loc}"]),
        ("oth07", 1, False, ["Sports equipment is not provided {loc}", "The gym is closed most of the time {loc}"]),
        ("oth08", 2, False, ["The office staff do not respond to emails {loc}", "Bonafide certificate request pending for weeks {loc}"]),
        ("oth09", 1, False, ["Need more cultural events {loc}", "Clubs are not given rooms for meetings {loc}"]),
        ("oth10", 3, True, ["A stranger was roaming in the campus at night {loc}", "Security guards are absent at the hostel gate at night {loc}",
                            "CCTV cameras are not working {loc} and thefts are happening"]),
        ("oth11", 2, False, ["Attendance was marked wrongly {loc}", "I was marked absent though I attended {loc}"]),
    ],
}

# (text, score modifier)
SCOPE = [("", 0), ("", 0), ("", 0), ("It affects only me.", -1), ("Only my seat has this problem.", -1),
         ("The whole class of 60 students is affected.", 1), ("All students of our department face this.", 1),
         ("The entire hostel block is affected.", 2), ("Hundreds of students across the campus are affected.", 2)]
IMPACT = [("", 0), ("", 0), ("", 0), ("It is a minor inconvenience.", -1), ("It can wait for a few days.", -1), ("Not urgent, but please look into it.", -1),
          ("Lectures are getting disturbed.", 1), ("We cannot conduct our practical sessions.", 1),
          ("Our semester exams start tomorrow.", 2), ("Students are missing their exams because of this.", 2)]
DURATION = [("", 0), ("", 0), ("", 0), ("It started today.", 0), ("I noticed it this morning.", 0), ("This has been going on for two weeks.", 1),
            ("We complained last month too but nothing happened.", 1)]
OPENERS = ["", "", "", "Respected sir/madam, ", "Hello, ", "Dear admin, ", "Please help. "]
CLOSERS = ["", "", "", " Kindly do the needful.", " Please resolve it soon.", " Thank you.",
           " Request immediate action."]
SAFETY_TAILS = ["", "Someone may get seriously injured.", "This is a safety hazard.", "It is dangerous for students."]


def add_typo(text, rnd):
    words = text.split()
    if len(words) < 4:
        return text
    i = rnd.randrange(len(words))
    w = words[i]
    if len(w) > 4:
        j = rnd.randrange(1, len(w) - 1)
        w = w[:j] + w[j + 1:] if rnd.random() < 0.5 else w[:j] + w[j] + w[j:]
        words[i] = w
    return " ".join(words)


def priority_from(sev, safety, mods):
    if safety:
        return "HIGH"
    score = 2 * sev + mods
    if score >= 6:
        return "HIGH"
    if score >= 3:
        return "MEDIUM"
    return "LOW"


def build():
    rnd = random.Random(SEED)
    rows = []
    for category, issues in ISSUES.items():
        for issue_id, sev, safety, phrasings in issues:
            for phrase in phrasings:
                for _ in range(VARIANTS_PER_PHRASING):
                    loc = rnd.choice(LOC[category])
                    body = phrase.replace("{loc}", loc).replace("  ", " ").strip()
                    scope, s_mod = rnd.choice(SCOPE)
                    impact, i_mod = rnd.choice(IMPACT)
                    dur, d_mod = rnd.choice(DURATION)
                    if sev == 3 or safety:
                        # serious issues are never described as minor
                        if s_mod < 0:
                            scope, s_mod = "", 0
                        if i_mod < 0:
                            impact, i_mod = "", 0
                    extras = [p for p in (scope, impact, dur) if p]
                    rnd.shuffle(extras)
                    parts = [body + "."] + extras
                    if safety:
                        tail = rnd.choice(SAFETY_TAILS)
                        if tail:
                            parts.append(tail)
                    text = rnd.choice(OPENERS) + " ".join(parts) + rnd.choice(CLOSERS)
                    if rnd.random() < 0.08:
                        text = add_typo(text, rnd)
                    rows.append({
                        "text": text.strip(),
                        "category": category,
                        "priority": priority_from(sev, safety, s_mod + i_mod + d_mod),
                        "issue_id": issue_id,
                        "source": "synthetic",
                    })
    rnd.shuffle(rows)
    # de-duplicate identical texts
    seen, unique = set(), []
    for r in rows:
        if r["text"].lower() not in seen:
            seen.add(r["text"].lower())
            unique.append(r)
    for i, r in enumerate(unique, 1):
        r["id"] = i
    with OUT.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["id", "text", "category", "priority", "issue_id", "source"])
        w.writeheader()
        w.writerows(unique)
    return unique


if __name__ == "__main__":
    data = build()
    from collections import Counter
    print(f"Wrote {len(data)} rows to {OUT}")
    print("Categories:", dict(Counter(r["category"] for r in data)))
    print("Priorities:", dict(Counter(r["priority"] for r in data)))
    print("Distinct issues:", len({r["issue_id"] for r in data}))
