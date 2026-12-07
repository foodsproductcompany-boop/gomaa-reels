import React from "react";
import { Composition, registerRoot } from "remotion";
import { Video } from "./Video";
import TL from "./timeline.json";
registerRoot(() => <Composition id="Ful3D" component={Video} durationInFrames={TL.total} fps={30} width={1080} height={1920} />);
