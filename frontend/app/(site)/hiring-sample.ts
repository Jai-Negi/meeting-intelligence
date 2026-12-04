// A second hand-written sample, used only by the landing page, so the five
// write-ups show different words from the hero. Not output from any recording.

export const HIRING = {
  summary:
    "The team agreed to hire a product designer, post the role on Monday and run interviews in the week of the 20th. Pay for the role is not settled yet.",
  action: { description: "Post the product designer role", owner: "Imran", due: "Monday" },
  decision: "Run interviews in the week of the 20th",
  length: 570,
  timeline: [
    { at: 0, time: "0:00", topic: "The open role" },
    { at: 220, time: "3:40", topic: "Interview week" },
    { at: 435, time: "7:15", topic: "Who sits on the panel" },
  ],
  email: {
    subject: "Designer hire: next steps",
    body: "Hi all,\n\nWe are posting the product designer role on Monday. Interviews run in the week of the 20th.\n\nImran will post the role.\n\nReply if anything here looks wrong.",
  },
};
