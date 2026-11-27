"""Indexed active-cue lookup for playback without scanning every subtitle."""
from bisect import bisect_right


class CueTimeline:
    def __init__(self, cues=()):
        self.rebuild(cues)

    def rebuild(self, cues):
        ordered=sorted(((cue['start'],cue['end'],index,cue) for index,cue in enumerate(cues)),
                       key=lambda item:(item[0],item[2]))
        self._starts=[];self._ends=[];self._indices=[];self._cues=[];self._prefix_end=[]
        maximum=-1
        for start,end,index,cue in ordered:
            self._starts.append(start);self._ends.append(end);self._indices.append(index);self._cues.append(cue)
            maximum=max(maximum,end);self._prefix_end.append(maximum)

    def active(self, position):
        stop=bisect_right(self._starts,position)
        first=bisect_right(self._prefix_end,position,0,stop)
        matches=[(self._indices[i],self._cues[i]) for i in range(first,stop)
                 if self._ends[i]>position]
        matches.sort(key=lambda item:item[0])
        return matches
