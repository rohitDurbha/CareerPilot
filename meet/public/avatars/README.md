# Interviewer avatar

`interviewer.glb` is the example avatar `mpfb.glb` from the [TalkingHead](https://github.com/met4citizen/TalkingHead) project. It was made with Blender and the [MPFB](https://static.makehumancommunity.org/mpfb.html) extension and is released under [CC0](https://creativecommons.org/public-domain/cc0/), so it can be used and changed freely.

The original file is about 37 MB. It was shrunk to about 11.5 MB with

```
python scripts/shrink_avatar.py mpfb.glb meet/public/avatars/interviewer.glb
```

which scales textures down to 1024 pixels, stores the blend shapes as sparse accessors and leaves out their normal deltas. The rig and all ARKit and Oculus viseme blend shapes are kept, so TalkingHead can still animate the face.
