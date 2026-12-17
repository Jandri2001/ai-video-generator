# AI short video generator

![Four frames from the videos: a big title, a large speed figure and subtitles with the spoken word in yellow](docs/frames.jpg)

*Frames from two videos made with this project. The illustrations are AI-generated.*

A Python project that turns a topic into a vertical video of about 55 seconds, with a script, voice-over, illustrations and subtitles. A second tool publishes the finished videos as Instagram Reels through Meta's official API.

I used it to make and publish 15 short videos in Spanish about cars. The idea and the visual design are mine. An AI coding assistant wrote the code. The code comments and the detailed guides are in Spanish.

## How it works

1. **Script:** Claude searches the web and writes the script scene by scene, with a source for each figure.
2. **Review:** the program shows the script and its warnings, and waits for my approval.
3. **Voice:** Azure Speech reads it and returns the exact time of every word.
4. **Illustrations:** FLUX, through fal.ai, draws one image per scene, all in the same style.
5. **Editing:** ffmpeg adds the camera movement, the subtitles and the large figures.
6. **Publishing:** the uploader takes the next video in the queue, publishes it and moves it to a "done" folder.

## Problems the project had to solve

### AI can make facts up

The program compares each source with the pages that Claude's web search returned, and marks the ones that don't match. It also warns me when a sentence says something was a law or a record in a given year and no source mentions that year. I still read every script before making the video.

The first version had a gap: it accepted a website's home page as a source if the search had returned any page of that site. Now the address has to be the exact page, and a test checks it.

### Every video costs money

Before each paid step, the program estimates the cost and stops if it would go over the limit. The default is €0.30 per video and €3 per batch. The estimate for a normal video is about €0.08.

### Showing a figure at the right moment

The voice service can split "2.209 km" into one word or two. The program compares only letters and digits, so it finds the figure in both cases and shows it when it is spoken.

### Not publishing twice

If Instagram returns an error when publishing, the uploader first checks whether the video was published anyway. Only then does it try again.

## Try it without keys or cost

You need Python 3.10 or later and ffmpeg. The test mode makes a sample video with placeholder images and no voice, and doesn't call any paid service:

```
cd generator
pip install -r requirements.txt
python main.py --dry-run
```

To run the tests, which don't use the network either:

```
cd generator
python -m unittest
cd ../uploader
python -m unittest
```

To make real videos, copy `.env.example` to `.env` and add your own keys. The steps are in the [generator guide](generator/README.md) and the [uploader guide](uploader/README.md), both in Spanish.

## What I would improve

- **More tests:** they cover the cost limits, the fact checks, the photo licences and the publishing queue, but not the video editing.
- **Smaller files:** `guion.py` has more than 1,000 lines and should be split.
