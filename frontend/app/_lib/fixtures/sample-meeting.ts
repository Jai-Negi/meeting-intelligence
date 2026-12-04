import type { EmailDraft, Flag, MeetingDetail } from "../types";

// A hand-written sample. It is not output from anyone's recordings, and the
// pages that show it say so in words.

export const SAMPLE_NAME = "Offsite planning check-in";
export const SAMPLE_NOTE =
  "Sample meeting. Written by hand to show the layout. This is not output from your recordings.";

export const SAMPLE_FLAGS: Flag[] = [
  {
    kind: "action_item",
    item_index: 2,
    code: "owner_not_in_transcript",
    detail: "Marcus is not named in the meeting",
  },
];

export const SAMPLE_MEETING: MeetingDetail = {
  job_id: "sample",
  status: "completed",
  text: null,
  language: "en",
  error: null,
  flags: SAMPLE_FLAGS,
  segments: [
    {
      start: 0,
      end: 9,
      text: "Okay, let's get going. We're keeping the offsite on the second of March, so please hold the day. First up is the budget. Sam, where are we on the venue?",
    },
    {
      start: 9,
      end: 21,
      text: "We have two quotes. The first is cheaper but leaves out catering. The second one came in on Tuesday and covers everything.",
    },
    {
      start: 21,
      end: 33,
      text: "Thanks. Dana, the budget has to go to finance too, so can you take that?",
    },
    {
      start: 33,
      end: 42,
      text: "Yes, I'll send the revised budget to Priya by Friday.",
    },
    {
      start: 42,
      end: 55,
      text: "Good. Then we're going with the vendor quote from Tuesday. Any objections? No? Good.",
    },
    {
      start: 55,
      end: 68,
      text: "Someone also needs to book the venue walkthrough, before the end of the month.",
    },
    {
      start: 68,
      end: 82,
      text: "Sam, can you check the catering numbers? We said forty people last time and I think that has gone up.",
    },
    {
      start: 82,
      end: 96,
      text: "Sure, I'll confirm the head count on Monday and update the sheet.",
    },
  ],
  summary: {
    overview:
      "The team kept the offsite on the second of March, chose the vendor quote from Tuesday and shared out the follow-up work on the budget, the venue walkthrough and the catering numbers.",
    key_points: [
      "Two venue quotes were compared. The Tuesday quote includes catering.",
      "The revised budget goes to Priya for finance sign-off.",
      "The catering head count may have gone up from forty.",
    ],
  },
  action_items: [
    { description: "Send the revised budget to Priya", owner: "Dana", due_date: "Friday" },
    {
      description: "Confirm the head count and update the catering sheet",
      owner: "Sam",
      due_date: "Monday",
    },
    { description: "Book the venue walkthrough", owner: "Marcus", due_date: "End of the month" },
  ],
  decisions: [
    {
      decision: "Go with the vendor quote from Tuesday",
      context: "It covers catering, which the cheaper quote leaves out.",
    },
    {
      decision: "Keep the offsite on the second of March",
      context: "Everyone is asked to hold the day.",
    },
  ],
  timeline: [
    { topic: "Offsite date and venue", summary: "The date stays. Two quotes are compared.", approx_time: "0:00" },
    { topic: "Budget and quote", summary: "Dana takes the budget to finance. The Tuesday quote wins.", approx_time: "0:21" },
    { topic: "Walkthrough and catering", summary: "The walkthrough needs an owner. Sam checks the head count.", approx_time: "0:55" },
  ],
};

export const SAMPLE_EMAIL: EmailDraft = {
  subject: "Offsite planning: what we agreed and who is doing what",
  body: `Hi all,

Thanks for the check-in. Here is where we landed.

We are keeping the offsite on the second of March, so please hold the day. We are going with the vendor quote from Tuesday, because it covers catering.

Next steps:
- Dana will send the revised budget to Priya by Friday.
- Sam will confirm the head count on Monday and update the catering sheet.
- The venue walkthrough still needs someone to book it, before the end of the month.

Reply if anything here looks wrong.`,
};
