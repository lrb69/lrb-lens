"""Offers the Lrb-Lens tools to AI apps through MCP:  python server.py

You don't normally run this yourself. An AI app or tests/try_tools.py starts it for you.
Never use print() here, because the app and the server talk through the same channel.
"""
import os
import sys
from pathlib import Path

HOME = Path(__file__).resolve().parent
os.chdir(HOME)  # so clips and models are found wherever the server is started from
sys.path.insert(0, str(HOME))

from functools import wraps
from typing import Any

from mcp.server import MCPServer
from mcp.server.mcpserver import Image
from mcp.server.mcpserver.exceptions import ToolError

from lens import scenes, tools

mcp = MCPServer("lrb-lens", log_level="ERROR", instructions=(
    "Lrb-Lens measures how anime is timed. At 24 frames per second, 'ones' means a new drawing every frame, "
    "'twos' every 2 frames, 'threes' every 3, 'fours' every 4, and a 'hold' is a drawing kept for 5 or more. "
    "Frames count from 0 and shots count from 1. Start with analyze_clip. The numbers are measured by a "
    "trained model that is good but not perfect, so do not add timing claims that the tools did not return."))


def tool(function):
    """Register a tool, passing on helpful messages when a request is wrong."""
    @wraps(function)
    def safe(*args, **kwargs):
        try:
            return function(*args, **kwargs)
        except tools.Problem as problem:
            raise ToolError(str(problem)) from problem
    return mcp.tool()(safe)


@tool
def list_clips() -> dict[str, Any]:
    """The names of all the clips that can be analyzed."""
    return tools.list_clips()


@tool
def analyze_clip(clip: str) -> dict[str, Any]:
    """Timing of a whole clip and a summary of each shot. A new clip can take a minute. Use this first."""
    return tools.analyze_clip(clip)


@tool
def get_shot(clip: str, shot: int) -> dict[str, Any]:
    """Every timing section inside one shot, in order, with exact frame numbers."""
    return tools.get_shot(clip, shot)


@tool
def find_moments(clip: str, timing: str, min_frames: int = 1) -> dict[str, Any]:
    """The parts of a clip with one timing: ones, twos, threes, fours or hold. Longest first, at most 10."""
    return tools.find_moments(clip, timing, min_frames)


@tool
def compare_shots(clip: str, shot_a: int, shot_b: int, other_clip: str = "") -> dict[str, Any]:
    """Compare two shots. Set other_clip if shot_b is in a different clip."""
    return tools.compare_shots(clip, shot_a, shot_b, other_clip)


@tool
def get_scene(clip: str, shot: int = 0) -> dict[str, Any]:
    """Who is on screen, for how long, and what they do. Leave shot out for the whole clip. A person checked these
    notes. Only some clips have them."""
    return scenes.get_scene(clip, shot)


@tool
def get_frame(clip: str, frame: int) -> list:
    """A picture of one frame, and which drawing it shows."""
    picture, words = tools.get_frame(clip, frame)
    return [words, Image(data=picture, format="jpeg")]


if __name__ == "__main__":
    mcp.run()
