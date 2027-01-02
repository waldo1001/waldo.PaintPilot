"""The chat beside the model: hands messages, with the spots the user marked, to an agent that paints in the open project.

The agent is Claude Code, run as published, with the sign-in the user has there. It reaches this process over MCP, so
it paints in the same project the viewer shows. Another agent can take its place: see ``Claude``.
"""

from __future__ import annotations

import base64
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import numpy as np
from PIL import Image

from . import example, library, views_of_spots
from .errors import Needs, PaintError
from .mcp_server import INSTRUCTIONS
from .session import Session

RULES = """\
You are PaintPilot. You paint the 3D model that the user has open, by chatting with him. He sees the model live beside this chat, and
sees your paint appear. Everything below about the tools applies; these rules come first:

- The project is open already. Do what he asks for and nothing else. A small wish is a small job: find the thing, paint it, check it, answer.
- Marked spots: he clicked on the model. "this", "here" and "it" mean that place. You get two pictures of each spot, with a cross on it, the
  view ids, and the numbers of the parts under the cross. Look at which part really is the thing he means: the smallest that
  covers it. When something is wrong at a spot, find out how far the mistake goes and repair all of it, not only the pixel he clicked.
- Before you answer: look at what you painted from at least two sides, close enough to see leftovers in gaps, between suckers, behind other parts
  and at the ends. Repair them. An object that goes on behind something else needs one colour on both sides.
- Never change other things. Use only_over when you can. Do not run snap_to_parts, clean_up, smooth_edges or finish_unpainted on the whole
  model unless he asks to finish or check the whole model.
- Do not save, unless he asks: there is a Save button.
- Answer in the language he writes in, in one to four short sentences, in plain words. No part numbers, view ids or tool names. Say what you painted, which
  colour (with its #RRGGBB code, the chat shows it as a swatch), and what you are not sure of. Do not use dashes as punctuation.
- When it really is not clear which thing or colour he means, ask one short question instead of painting. He can mark a spot to answer.
- Named things: the notes list things on this model that have a name, with their parts. Use those parts when he uses the name. The paint tools
  ask what you paint: give the thing its name there, in his words and language. Use name_thing only to correct a name or to forget one.
- Variations: when he wants to compare or is not sure ("show me three versions", "what would look good?"), use show_variations instead
  of painting. He sees them side by side on the model and picks one himself. Make them clearly different, with short names, and say in one
  sentence what each is. When only the colour of a whole filament changes, use toolheads: that costs no extra tool changes.
- A picture he gives you is an example, unless he says otherwise: a photo or drawing of how it should look, or a screenshot of this model
  that shows a mistake. Take over the colours and where they sit, not its shapes.
- A colour plan for a whole model: look around first, then tell him in at most eight short lines which thing gets which colour, and which
  filament goes in which toolhead. Paint nothing until he agrees. Then paint all of it, from large to small, name the things, and check with
  inspect. This is the one job that may take long.
- Filaments he owns: when list_filaments is not empty, propose only those for the toolheads, by name, unless he asks for something else.
- After you finish, the app itself looks for small missed bits at the edge of what you painted and repairs them. That is no reason to be careless:
  it does not find whole things that you forgot.
- He can take your work back himself. A note in brackets tells you when he did, or when he painted by hand.

"""
PLAYED = "The user played a recorded answer. You did not paint that yourself. Look at the model before you go on."
BUSY = "Still working on your last message. Wait, or stop it."
MODELS = {"sonnet": "Sonnet", "opus": "Opus", "haiku": "Haiku"}
PACES = {"quick": "Quick", "normal": "Normal", "detailed": "Detailed"}
# In the pace Detailed one message is worked on in rounds, until the model was looked at or one of these is reached.
ROUNDS = 4  # extra rounds after the first
MINUTES = 20  # after this no new round starts
BARE = 0.5  # percent of the surface without paint
# The pace goes with a message, not in the rules: Claude Code keeps the system prompt of the first message of a conversation.
QUICK_NOTE = (
    "Pace: quick. He wants a first impression, fast. For this message, this replaces the rule to look from two sides and step 6 of the instructions. "
    "Look around once. Paint from large to small with whole parts: show_parts and fill_parts, coarse, and medium only where a coarse part holds things that need different colours. "
    "Give things their name. Leave small details in the colour of what they sit on. Finish with finish_unpainted when he asked for the whole model. "
    "Then look around once more and repair only what is plainly wrong from a distance. Do not zoom in, and do not use inspect, the find tools, snap_to_parts, clean_up or smooth_edges, unless he asks for that in this message. "
    "Do not ask about taste: choose, and say in one sentence what you chose. A colour change during the print still needs his yes. When he asks only for a plan or for variations, paint nothing, as always. "
    "Use the loaded filaments: plain ones for large surfaces, mixes of them only for details, as the instructions say. Only when the model has no paint at all may you change toolhead colours without his yes; then say which filament goes in which toolhead."
)
NORMAL_NOTE = "Pace: normal. The usual rules count again, also those for looking and checking."
DETAILED_NOTE = (
    "Pace: detailed. He wants a finished result, ready to print, and gives you the time. Zoom in until the thing fills the picture, look at it from all sides, also from above and below and behind other parts, "
    "and repair borders, gaps, ends and backs. Look again after every repair."
)
WHOLE_NOTE = (
    "This is about the whole model. Keep the colours and the named things that are there, also paint that he made by hand: refine, do not start over, and do not change the filaments. Do step 6 of the instructions completely, "
    "with the tools for the whole model. The app measures how much of the surface you looked at with inspect and sends you back when it is too little."
)
THING_NOTE = "Only what he asks for: do not touch other things. Use inspect only when he asks for the whole model."
GO_ON_NOTE = "This goes on with the last job, which stopped at a limit. You looked at {looked}% of the surface up close already, and inspect goes on with the rest: leave width_mm out."
AGAIN_NOTE = "Round 2, from the app, not from him. Look once more at everything you painted for his last message, up close and from all sides, and repair what is not right. Do not touch other things. Then answer him again, about the whole job, in the same way."
# The project belongs to the viewer: the agent must not swap it under the user.
NOT_ALLOWED = ("open_project", "study_picture", "create_project", "list_printers", "import_v2_paint", "slice_check")
STEPS = {
    "render_view": "Looking", "look_around": "Looking around", "inspect": "Checking up close", "show_parts": "Finding the parts",
    "show_regions": "Finding the parts", "streak": "Painting streaks", "match_color": "Working out the colour", "define_mix": "Mixing a colour",
    "set_toolhead_color": "Changing a filament colour", "remove_unused_mixes": "Tidying the colours", "list_palette": "Looking at the colours", "paint_stats": "Measuring",
    "undo": "Taking a step back", "save_project": "Saving", "find_half_painted": "Checking the work", "find_odd_parts": "Checking the work",
    "color_change_options": "Looking for a free toolhead", "add_color_change": "Adding a colour change",
    "remove_color_change": "Taking a colour change away", "find_patches": "Looking for missed spots", "show_variations": "Making variations", "name_thing": "Remembering names", "list_filaments": "Looking at your filaments", "study_picture": "Studying the picture",
}


def _picture(data: str) -> bytes:
    """A picture from the browser (base64, with or without data: in front) as a JPEG of a modest size."""
    try:
        picture = Image.open(io.BytesIO(base64.b64decode(data.rsplit(",", 1)[-1])))
        picture.thumbnail((1200, 1200))
        out = io.BytesIO()
        picture.convert("RGB").save(out, "JPEG", quality=88)
    except (ValueError, OSError, Image.DecompressionBombError) as error:
        raise PaintError("That is not a picture that can be read. Use a PNG or JPEG.") from error
    return out.getvalue()


def _small(data: bytes) -> str:
    """For the chat itself."""
    picture = Image.open(io.BytesIO(data))
    picture.thumbnail((240, 240))
    out = io.BytesIO()
    picture.save(out, "JPEG", quality=80)
    return "data:image/jpeg;base64," + base64.b64encode(out.getvalue()).decode()


def _good(result: dict | None) -> bool:
    return result is not None and not result.get("is_error")


def _still_open(care: dict, shown_before: int | None, called: set, told: set) -> list[str]:
    """What the next round of a job for the whole model has to do. ``told`` keeps what is said only once."""
    lines = []
    if care["left"] != 0 and (shown_before is None or care["left"] is None or care["close_ups"] > shown_before):
        lines.append(f"You looked at {care['looked']:.0f}% of the surface up close. Go on with inspect until left is 0, and repair what you see.")
    if care["bare"] > BARE and "bare" not in told:
        told.add("bare")
        lines.append(f"{care['bare']:.1f}% of the surface has no paint. Paint it, or leave it when it is meant to be bare.")
    if "find_half_painted" not in called and "halves" not in told:
        told.add("halves")
        lines.append("You did not look for half painted parts yet. Use find_half_painted. Not all it lists is wrong: a part can hold two things.")
    return lines


def _block(data: bytes) -> dict:
    return {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": base64.b64encode(data).decode()}}


class Claude:
    """Claude Code on the command line, one run per message; it remembers the conversation by its session id."""

    def __init__(self, command: str = "claude"):
        self.command = command

    def find(self) -> str | None:
        """A start from Finder does not know the user's own folders for programs: look where the installer of Claude Code
        puts it, then ask his shell."""
        found = shutil.which(self.command)
        name_only = not os.path.dirname(self.command)
        if not found and name_only:
            own = Path.home() / ".local" / "bin" / (self.command + (".exe" if os.name == "nt" else ""))
            if own.is_file() and os.access(own, os.X_OK):
                found = str(own)
        if not found and name_only and os.name == "posix":
            shell = os.environ.get("SHELL", "/bin/zsh")
            try:
                told = subprocess.run([shell, "-lic", f"command -v {self.command}"], capture_output=True, encoding="utf-8", errors="replace", timeout=15, stdin=subprocess.DEVNULL)
                found = next((l for l in reversed(told.stdout.split()) if os.access(l, os.X_OK) and os.path.isabs(l)), None)
            except (OSError, subprocess.SubprocessError):
                pass
        return found

    def start(self, content: list[dict], tools_at: str, model: str, conversation: str | None) -> subprocess.Popen:
        program = self.find()
        if not program:
            raise Needs("claude", "Claude Code is not installed. See https://code.claude.com/docs, then start 'claude' once to sign in.")
        servers = {"mcpServers": {"paintpilot": {"type": "http", "url": tools_at}}}
        # The rules and the address go in files: Windows allows only a short command line. They are gone when the run ends.
        told = tempfile.TemporaryDirectory(prefix="paintpilot-told-", ignore_cleanup_errors=True)
        rules, tools = os.path.join(told.name, "rules.md"), os.path.join(told.name, "tools.json")
        for path, text in ((rules, RULES + INSTRUCTIONS), (tools, json.dumps(servers))):
            with open(path, "w", encoding="utf-8") as file:
                file.write(text)
        arguments = [
            program, "-p", "--model", model, "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
            "--system-prompt-file", rules, "--setting-sources", "", "--mcp-config", tools, "--strict-mcp-config",
            "--tools", "", "--allowedTools", "mcp__paintpilot", "--disallowedTools", ",".join(f"mcp__paintpilot__{t}" for t in NOT_ALLOWED),
        ]
        if conversation:
            arguments += ["--resume", conversation]
        errors = tempfile.TemporaryFile("w+", encoding="utf-8", errors="replace")
        # An own empty folder: nothing of the user's other projects gets into the conversation.
        folder = os.path.join(tempfile.gettempdir(), "paintpilot-chat")
        os.makedirs(folder, exist_ok=True)
        # Claude Code may need the node that is installed next to it.
        around = {**os.environ, "PATH": os.path.dirname(program) + os.pathsep + os.environ.get("PATH", "")}
        process = subprocess.Popen(arguments, cwd=folder, env=around, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=errors,
                                   encoding="utf-8", errors="replace")
        process.errors_file, process.told = errors, told
        try:
            process.stdin.write(json.dumps({"type": "user", "message": {"role": "user", "content": content}}) + "\n")
            process.stdin.close()
        except OSError:
            pass  # it stopped at once; the reader reports why
        return process

    @staticmethod
    def stop(process: subprocess.Popen) -> None:
        if os.name == "nt" and process.poll() is None:
            # Claude Code can be behind a .cmd file there; ending only that leaves Claude Code itself painting on.
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True)
        process.terminate()

    @staticmethod
    def tidy(process: subprocess.Popen) -> None:
        """After a run: away with what was only there for that run."""
        process.errors_file.close()
        process.told.cleanup()


class Chat:
    def __init__(self, session: Session, agent: Claude | None = None):
        self.session, self.agent = session, agent or Claude()
        self.tools_at = ""  # set when the server knows its address
        self.model = "sonnet"
        self.lock = threading.RLock()
        self.version = 0
        self.checking = True  # look over the work after every message that painted
        self._clear()

    def _clear(self) -> None:
        self.messages: list[dict] = []
        self.conversation: str | None = None
        self.running: subprocess.Popen | None = None
        self.busy = False
        self.session.in_message = False
        self.unfinished: tuple | None = None  # how the model was when a job for the whole model stopped at a limit
        self.pace = "normal"  # belongs to the project, other than the model
        self.notes: list[str] = []
        self.seen_operation, self.seen_place = 0, None
        self.project = getattr(self.session, "opened", 0)
        self.version += 1

    def _follow_project(self) -> None:
        if self.project != self.session.opened:
            self.stop()
            self._clear()

    def state(self) -> dict:
        with self.lock:
            self._follow_project()
            hidden = ("before",)
            return {"version": self.version, "busy": self.busy, "model": self.model, "models": MODELS, "pace": self.pace, "paces": PACES,
                    "messages": [{k: v for k, v in m.items() if k not in hidden} | ({"can_go_back": bool(m["before"])} if m["who"] == "you" else {}) for m in self.messages]}

    def _seen(self) -> None:
        self.seen_operation, self.seen_place = self.session.operations, self.session._place()

    def _stand(self) -> tuple:
        """Changes with every paint, Undo and project, not with a filament colour. Undo and then Redo give the same."""
        return (self.session.opened, self.session._place(), self.session.operations)

    def _changed(self) -> None:
        self.version += 1

    def before(self, number: int) -> dict:
        """How the model was when a message was sent: operation, colours and mixes."""
        with self.lock:
            self._follow_project()
            message = next((m for m in self.messages if m["id"] == number and m["who"] == "you"), None)
            if message is None:
                raise PaintError("That message is not there any more.")
            if not message["before"]:
                raise PaintError("The project was changed outside PaintPilot since then.")
            return message["before"]

    # ------------------------------------------------------------ kept between sessions

    def export(self) -> dict:
        with self.lock:
            self._follow_project()
            return {"messages": [dict(m) for m in self.messages], "conversation": self.conversation, "model": self.model, "pace": self.pace,
                    "notes": list(self.notes), "seen": [self.seen_operation, self.seen_place]}

    def restore(self, kept: dict, steps: bool) -> None:
        """Bring a chat back. Without the undo steps, its messages cannot be taken back any more."""
        with self.lock:
            self._follow_project()
            self.messages, self.conversation = kept["messages"], kept["conversation"]
            self.model = kept["model"] if kept["model"] in list(MODELS) else "sonnet"
            self.pace = kept.get("pace") if kept.get("pace") in list(PACES) else "normal"
            self.notes, (self.seen_operation, self.seen_place) = list(kept["notes"]), kept["seen"]
            for message in self.messages:
                if message.get("state") == "working":
                    message.update(state="stopped", text="PaintPilot was closed while this was going on.", seconds=0)
                    message.pop("step", None), message.pop("started", None)
                    self.notes.append("PaintPilot was closed before you were ready with the last message. Look at what is there before you go on.")
                if not steps:
                    message.pop("doubts", None)
                    if message["who"] == "you":
                        message["before"] = None
            if not steps:
                self.notes.append("The project was changed outside PaintPilot since the last message. Look again before you rely on what you knew.")
                self._seen()
            self._changed()

    # ------------------------------------------------------------ sending

    @staticmethod
    def _known_pace(pace: str) -> None:
        if pace not in list(PACES):  # a list or an object is as unknown as a wrong word
            raise PaintError(f"pace is {', '.join(PACES)}")

    def set_pace(self, pace: str) -> dict:
        """Also while a message is being worked on: it counts from the next one."""
        with self.lock:
            self._follow_project()
            self._known_pace(pace)
            self.pace = pace
            self._changed()
            return {"pace": pace}

    def send(self, text: str, spots: list[dict], camera, model: str | None = None, pictures: list[str] = (), look: str | None = None,
             pace: str | None = None, whole: bool = False) -> dict:
        """With ``whole`` the message is a detailed one about the whole model, and the pace of the project stays."""
        text = text.strip()
        with self.lock:
            self._follow_project()
            if self.busy:
                raise PaintError(BUSY)
            if not whole and not text and not spots and not pictures and not look:
                raise PaintError("Type what you want, or mark a spot.")
            text = text or ("Finish this in detail." if whole else f"Paint this model in the look {look}." if look else "Paint it like this picture." if pictures else "Fix this.")
            given = [_picture(p) for p in pictures[:4]]
            self.session._need_project()
            if model and model not in MODELS:
                raise PaintError(f"model is {', '.join(MODELS)}")
            if pace is not None and not whole:
                self._known_pace(pace)
            self.model, self.pace = model or self.model, self.pace if whole else pace or self.pace
            now = "detailed" if whole else self.pace  # of this message
            with self.session.lock:
                before = {**self.session.moment(), "operation": self.session.operations}
                extra = ""
                kept = (self.session.toured, self.session.shown_at)  # for a message that cannot start
                if look:
                    extra, shown = library.use_look(self.session, look)
                    given = [_picture(p) for p in shown] + given
                try:
                    going_on = whole and self.unfinished == self._stand() and self.session.looked_at() > 0
                    content = self._content(text, spots, camera, given, extra, now, whole, going_on)
                    if not going_on:
                        self.session.begin_tour()  # what was looked at for an earlier message does not count
                    self.session.in_message = True
                    process = self.agent.start(content, self.tools_at, self.model, self.conversation)
                    if not going_on:
                        self.session.rows_shown = {}  # the lists of a check start at their first row again
                except Exception:
                    self.session.toured, self.session.shown_at = kept
                    self.session.in_message = False
                    self.session.restore(**before)
                    raise
            number = len(self.messages) + 1
            self.messages.append({"id": number, "who": "you", "text": text, "spots": spots, "before": before, "back": False,
                                  "pictures": [_small(p) for p in given], "pace": now})
            answer = {"id": number + 1, "who": "paintpilot", "text": "", "steps": 0, "step": "Thinking", "state": "working", "started": time.time(), "pace": now}
            self.messages.append(answer)
            self.running, self.busy = process, True
            self.notes = []
            self._changed()
        threading.Thread(target=self._work, args=(process, answer, content, before, whole, going_on), name=f"paintpilot-job-{number}", daemon=True).start()
        return {"sent": number}

    def play(self, step: int) -> dict:
        """In the example, without an agent: a sentence and its answer as they were recorded, and the paint of then."""
        with self.lock:
            self._follow_project()
            if not example.is_open(self.session):
                raise PaintError("Only the example has recorded answers.")
            if self.busy:
                raise PaintError(BUSY)
            steps = example.recording()["steps"]
            if not 0 <= step < len(steps):
                raise PaintError("There is no such recorded answer.")
            kept = steps[step]
            with self.session.lock:
                before = {**self.session.moment(), "operation": self.session.operations}
                states = np.frombuffer(base64.b64decode(kept["states"]), "<i2")
                self.session.put_paint(f"Recorded: {kept['say']}", states, kept["trees"], kept["colors"], kept["mixes"], kept.get("later", ()))
                self._seen()
            number = len(self.messages) + 1
            self.messages.append({"id": number, "who": "you", "text": kept["say"], "spots": [], "before": before, "back": False, "pictures": []})
            self.messages.append({"id": number + 1, "who": "paintpilot", "text": kept["answer"], "steps": kept["tools"], "seconds": kept["seconds"],
                                  "state": "done", "recorded": True})
            if PLAYED not in self.notes:
                self.notes.append(PLAYED)
            self._changed()
            return {"played": number}

    def _content(self, text: str, spots: list[dict], camera, given: list[bytes] = (), extra: str = "", pace: str = "normal",
                 whole: bool = False, going_on: bool = False) -> list[dict]:
        session = self.session
        by_hand = [o for o in session.done if o.number > self.seen_operation]
        notes = list(self.notes)
        if by_hand:
            what = "the last time you worked" if self.conversation else "the project was opened"
            notes.append(f"The user painted by hand since {what}: {len(by_hand)} strokes or fills. Leave them, unless he asks.")
        elif self.conversation and not notes and session._place() != self.seen_place:
            notes.append("The user undid some of your last steps by hand.")
        if pace == "quick":
            notes.insert(0, QUICK_NOTE)
        elif pace == "detailed":
            go_on = " " + GO_ON_NOTE.format(looked=f"{session.looked_at():.0f}") if going_on else ""
            notes.insert(0, f"{DETAILED_NOTE} {WHOLE_NOTE if whole else THING_NOTE}{go_on}")
        elif next((m["pace"] for m in reversed(self.messages) if m["who"] == "you" and "pace" in m), pace) != pace:
            notes.insert(0, NORMAL_NOTE)
        lines = [f"[{n}]" for n in notes]
        content: list[dict] = [_block(p) for p in given]
        if extra:
            lines.append(f"[{extra}]")
        elif given:
            lines.append(f"[The first {len(given)} picture(s) of this message come from him.]")
        if session.names:
            lines.append("[Named things: " + "; ".join(f"{t['name']} = {t['detail']} {', '.join(map(str, t['parts']))} (now mostly colour {t['color']})" for t in session.things()) + "]")
        if camera is not None:
            lines.append(f"[He is looking at view {session.see(camera)}. Left, right, front and back in his words may be as he sees them there.]")
        for number, spot in enumerate(spots, 1):
            told, pictures = views_of_spots.describe(session, spot, number)
            lines.append(f"[{told}]")
            for picture in pictures:
                data = io.BytesIO()
                picture.save(data, "JPEG", quality=88)
                content.append(_block(data.getvalue()))
        content.append({"type": "text", "text": "\n".join([*lines, text])})
        return content

    # ------------------------------------------------------------ the answer

    def _work(self, process: subprocess.Popen, answer: dict, content: list[dict], before: dict, whole: bool, going_on: bool) -> None:
        called: set[str] = set()  # the tools the agent used in this job
        process, result = self._run(process, answer, content, called, lambda: self.messages[-14:-2])
        rounds: dict = {}  # what a detailed answer tells about them
        if answer["pace"] == "detailed" and _good(result):
            process, result, rounds = self._go_on(process, answer, before, whole, result, called)
        found = {}
        if _good(result) and self.checking and answer["state"] == "working" and self.session.operations > before["operation"]:
            with self.lock:
                answer["step"] = "Checking for missed bits"
                self._changed()
            try:
                self.session.name_painted(before["operation"])
                found = self.session.check(**before)
            except Exception as trouble:  # the work itself is fine, so it must not get lost over this
                print(f"PaintPilot: the check failed: {trouble!r}", file=sys.stderr)
        self._finish(process, answer, result, found, before, rounds, going_on)

    def _run(self, process: subprocess.Popen, answer: dict, content: list[dict], called: set, earlier, head: str = "",
             prefix: str = "") -> tuple[subprocess.Popen, dict | None]:
        """Follow one run to its end. When Claude Code forgot the conversation, a new one is told what was said:
        the messages that ``earlier`` gives, and ``head`` before the text of this run."""
        steps = answer["steps"]
        result = self._read(process, answer, called, prefix)
        error = "" if _good(result) else f"{(result or {}).get('result') or (result or {}).get('errors') or ''} {self._why(process)}"
        if "No conversation found" in error and answer["state"] == "working" and answer["steps"] == steps:
            said = "\n".join(f"{'He' if m['who'] == 'you' else 'You'}: {m['text'][:400]}" for m in earlier() if m["text"])
            content = [*content[:-1], {"type": "text", "text": f"[What you two said before, about this model:\n{said}]\n{head}{content[-1]['text']}"}]
            with self.lock:
                try:
                    if answer["state"] != "working":
                        raise PaintError("He stopped it meanwhile.")
                    again = self.agent.start(content, self.tools_at, self.model, None)
                    self.agent.tidy(process)
                    process = self.running = again
                    self.conversation = None
                except (PaintError, OSError):
                    pass  # the old run says what went wrong
            result = self._read(process, answer, called, prefix)
        return process, result

    def _go_on(self, process: subprocess.Popen, answer: dict, before: dict, whole: bool, result: dict,
               called: set) -> tuple[subprocess.Popen, dict, dict]:
        """Detailed: more rounds until the work is good or a limit is reached. Gives the last run, the result of the
        last good round, and what the answer tells about the rounds."""
        head = f"[{DETAILED_NOTE} {WHOLE_NOTE if whole else THING_NOTE}]\n"
        tells, told, entire = {"rounds": 1}, set(), False
        shown_before = None  # how many close-ups were shown by the end of the round before
        try:
            if not whole and self.session.operations <= before["operation"]:
                return process, result, tells  # a question or a plan
            entire = whole or "inspect" in called or self.session.repainted(**before) > 0.5  # decided once
            while answer["state"] == "working":
                number = tells["rounds"] + 1
                if entire:
                    care = self._measure(answer, tells)
                    lines = _still_open(care, shown_before, called, told)
                    shown_before = care["close_ups"]
                    if not lines:
                        if care["left"] != 0:
                            tells["limit"] = "stuck"
                        break
                    if number > 1 + ROUNDS:
                        tells["limit"] = "rounds"
                        break
                    prompt = (f"[Round {number}, from the app, not from him. {' '.join(lines)} Keep the colours. "
                              "Then answer him again, about the whole job, in the same way.]")
                elif number > 2:
                    break
                else:
                    prompt = f"[{AGAIN_NOTE}]"
                if time.time() - answer["started"] >= MINUTES * 60:
                    if entire:
                        tells["limit"] = "time"
                    break
                again = None
                try:
                    started = self._next_round(answer, prompt, number)
                    if started is None:
                        break  # he stopped it
                    process, again = self._run(started, answer, [{"type": "text", "text": prompt}], called,
                                               lambda: [*self.messages[-13:-1], {"who": "paintpilot", "text": result.get("result") or ""}],
                                               head, f"Round {number}: ")
                except Exception as trouble:
                    print(f"PaintPilot: round {number} failed: {trouble!r}", file=sys.stderr)
                    process = self._end_run(answer, process)
                if not _good(again):
                    if answer["state"] == "working":
                        tells["limit"] = "trouble"
                        if entire:
                            self._measure(answer, tells)  # the failed round may have painted
                    break
                # A good round can end without words; then the text of the round before stays.
                result = again if str(again.get("result") or "").strip() else {**again, "result": result.get("result")}
                tells["rounds"] = number
        except Exception as trouble:  # the work so far is fine, and the chat must not stay busy
            print(f"PaintPilot: the rounds ended early: {trouble!r}", file=sys.stderr)
        return process, result, tells

    def _measure(self, answer: dict, tells: dict) -> dict:
        """What was looked at and what is bare, also kept for the answer. Without ``self.lock``, so that Stop works."""
        with self.lock:
            if answer["state"] == "working":
                answer["step"] = "Measuring"
                self._changed()
        care = self.session.care()
        tells.update(looked=care["looked"], bare=care["bare"])
        return care

    def _end_run(self, answer: dict, process: subprocess.Popen) -> subprocess.Popen:
        """After a run that could not be followed to its end: end it, and give it to ``_finish``."""
        with self.lock:
            if self.running is not None and self.messages and self.messages[-1] is answer:  # still this job's
                process = self.running
                self.agent.stop(process)
        process.wait()
        return process

    def _next_round(self, answer: dict, prompt: str, number: int) -> subprocess.Popen | None:
        """Start a round, unless he stopped meanwhile or another project was opened. Under the lock, so that Stop
        either comes first or ends the new run."""
        with self.lock:
            self._follow_project()
            if answer["state"] != "working":
                return None
            again = self.agent.start([{"type": "text", "text": prompt}], self.tools_at, self.model, self.conversation)
            self.agent.tidy(self.running)
            self.running = again
            answer["step"] = f"Round {number}: Thinking"
            self._changed()
            return again

    def _finish(self, process: subprocess.Popen, answer: dict, result: dict | None, found: dict, before: dict, rounds: dict,
                going_on: bool) -> None:
        with self.lock:
            stopped = answer["state"] == "stopped"
            answer["seconds"] = round(time.time() - answer.pop("started", time.time()))
            answer.pop("step", None)
            answer["painted"] = self.session.operations > before["operation"]
            # After Stop nothing was measured to the end, and no limit ended it.
            answer.update({k: v for k, v in rounds.items() if k == "rounds"} if stopped else rounds)
            if not stopped:
                good = _good(result)
                answer["state"] = "done" if good else "failed"
                answer["text"] = (result or {}).get("result") or self._why(process)
                answer["repaired"], answer["doubts"] = found.get("repaired", 0), found.get("doubts", [])
                if found.get("mixed") is not None:
                    answer["mixed"] = found["mixed"]
                if answer["repaired"]:
                    self.notes.append(f"The app repaired {answer['repaired']} small bits that you missed last time.")
            # Every answer says anew whether there is something to go on with.
            if going_on and answer["state"] == "failed" and self.session.operations == before["operation"]:
                answer["goes_on"] = True  # it failed before it painted anything: there is still the same to go on with
            else:
                self.unfinished = self._stand() if not stopped and "limit" in answer and "looked" in answer else None
            if self.running is process:
                self.running, self.busy = None, False
                self.session.in_message = False
                self._seen()
            self._changed()
        self.agent.tidy(process)

    def _read(self, process: subprocess.Popen, answer: dict, called: set, prefix: str = "") -> dict | None:
        """Follow one run of the agent to its end."""
        result = None
        for line in process.stdout:
            try:
                event = json.loads(line)
            except ValueError:
                continue
            with self.lock:
                if event.get("type") == "assistant":
                    for block in event["message"]["content"]:
                        if block.get("type") == "tool_use":
                            name = block["name"].rsplit("__", 1)[-1]
                            preview = isinstance(block.get("input"), dict) and block["input"].get("preview")
                            called.add(name)
                            answer["steps"] += 1
                            answer["step"] = prefix + STEPS.get(name, "Trying it out" if preview else "Painting")
                            self._changed()
                elif event.get("type") == "result":
                    result = event
                if event.get("session_id"):
                    kept = event["session_id"]
                    if self.running is process:
                        self.conversation = kept
        process.wait()
        return result

    @staticmethod
    def _why(process: subprocess.Popen) -> str:
        process.errors_file.seek(0)
        last = process.errors_file.read().strip().splitlines()[-3:]
        return "Claude Code stopped without an answer. " + (" ".join(last) or "Start 'claude' in a terminal to see if you are signed in.")

    def stop(self) -> dict:
        with self.lock:
            process = self.running
            if process is None:
                return {"stopped": False}
            for message in self.messages:
                if message.get("state") == "working":
                    message["state"], message["text"] = "stopped", "Stopped. What was painted so far is still there."
            self.notes.append("The user stopped you before you were ready with the last message.")
            self.agent.stop(process)
            self._changed()
            return {"stopped": True}

    def look_at(self, number: int, which: list[int], fix: bool) -> dict:
        """The user's decision on doubtful places under an answer: repair them, or they are fine."""
        with self.lock:
            self._follow_project()
            if self.busy:
                raise PaintError("Stop the work first.")
            message = next((m for m in self.messages if m["id"] == number and m.get("doubts")), None)
            if message is None:
                raise PaintError("Those places are not there any more.")
            chosen = [d for i, d in enumerate(message["doubts"]) if i in which]
            out = self.session.fix_doubts(chosen) if fix else {}
            message["doubts"] = [d for i, d in enumerate(message["doubts"]) if i not in which]
            self._changed()
            return out

    def picked(self, name: str | None) -> None:
        """Tell the agent what the user chose."""
        with self.lock:
            self.notes.append(f"He picked the variation \"{name}\"; it is painted now." if name else "He wanted none of the variations.")
            self._changed()

    def back(self, number: int) -> dict:
        """Put the model back as it was before a message."""
        with self.lock:
            self._follow_project()
            if self.busy:
                raise PaintError("Stop the work first.")
            message = next((m for m in self.messages if m["id"] == number and m["who"] == "you"), None)
            if message is None or message["back"]:
                raise PaintError("There is nothing to take back for that message.")
            if not message["before"]:
                raise PaintError("The project was changed outside PaintPilot since then, so this cannot be taken back any more.")
            out = self.session.restore(**message["before"])
            for later in self.messages:
                if later["id"] >= number:
                    later["back"] = True
            self._seen()
            short = message["text"][:80]
            self.notes.append(f"The user took back all paint since his message \"{short}\". The model is as it was before it.")
            self._changed()
            return out
