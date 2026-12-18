"""Sample session endpoint matching frontend/src/lib/sampleData.js."""

from fastapi import APIRouter
from ..schemas import SampleDataResponse

router = APIRouter(prefix="/api", tags=["sample"])

SAMPLE_PAYLOAD = {
    "session": {
        "id": "sample-ds-001",
        "subject": "Data Structures",
        "examDate": "2026-12-30",
        "daysToExam": 12,
        "studyHoursPerDay": 4,
        "topicPrompt": (
            "Analyze Data Structures past papers and syllabus to identify "
            "high-weightage topics, predicted questions, and syllabus gaps."
        ),
        "language": "English",
        "selectedOutputs": [
            "cited_report",
            "topic_heatmap",
            "predicted_questions",
            "study_plan",
        ],
        "sources": [
            {
                "id": "src-syl-1",
                "kind": "syllabus",
                "name": "Syllabus_DataStructures.pdf",
                "meta": "PDF, 9 pages",
                "url": None,
                "accessedAt": None,
            },
            {
                "id": "src-link-1",
                "kind": "web",
                "name": "en.wikipedia.org/wiki/AVL_tree",
                "meta": "Website link",
                "url": "https://en.wikipedia.org/wiki/AVL_tree",
                "accessedAt": "Dec 18, 2026",
            },
        ],
    },
    "traceRun": {
        "id": "run-sample-001",
        "goal": "What will be asked in Data Structures?",
        "status": "waiting_approval",
        "currentStep": 7,
        "totalSteps": 12,
        "isReplay": True,
        "plan": [
            {"id": "step-1", "title": "Unit 1 frequency", "status": "Done"},
            {"id": "step-2", "title": "Unit 2 frequency", "status": "Done"},
            {"id": "step-3", "title": "Trees: how often?", "status": "Running"},
            {"id": "step-4", "title": "Syllabus vs paper gaps", "status": "Pending"},
            {"id": "step-5", "title": "Question types, marks", "status": "Pending"},
            {"id": "step-6", "title": "Textbook scope (web)", "status": "Pending"},
        ],
        "events": [
            {
                "id": "evt-1",
                "agent": "Planner",
                "summary": "made 6 sub-questions",
                "tool": None,
                "toolArgs": None,
                "status": "OK",
                "duration": "0.8 s",
                "observation": None,
                "inputJson": {
                    "subject": "Data Structures",
                    "documentsCount": 6,
                    "goal": "What will be asked in Data Structures?",
                },
                "outputJson": {
                    "subQuestions": [
                        "Unit 1 frequency",
                        "Unit 2 frequency",
                        "Trees: how often?",
                        "Syllabus vs paper gaps",
                        "Question types, marks",
                        "Textbook scope (web)",
                    ],
                },
            },
            {
                "id": "evt-2",
                "agent": "Researcher",
                "tool": "count_topic_frequency",
                "toolArgs": '"Trees"',
                "status": "OK",
                "duration": "0.2 s",
                "observation": "Observed: 4 of 5 papers (2021, 2022, 2023, 2024)",
                "inputJson": {
                    "topic": "Trees",
                    "papers": ["P2020", "P2021", "P2022", "P2023", "P2024"],
                },
                "outputJson": {
                    "count": 4,
                    "totalPapers": 5,
                    "years": [2021, 2022, 2023, 2024],
                    "totalMarks": 34,
                },
            },
            {
                "id": "evt-3",
                "agent": "Researcher",
                "tool": "search_documents",
                "toolArgs": '"AVL rotation"',
                "status": "OK",
                "duration": "0.5 s",
                "observation": "Observed: 3 chunks, P2022 page 3 is the best match",
                "inputJson": {"query": "AVL rotation", "top_k": 3},
                "outputJson": {
                    "matches": [
                        {
                            "chunkId": "P2022-p3-c2",
                            "score": 0.94,
                            "snippet": "Q3. Explain AVL rotations with a suitable example.",
                        },
                        {
                            "chunkId": "SYL-p2-c1",
                            "score": 0.88,
                            "snippet": "Unit 3: Trees, AVL trees, rotations.",
                        },
                        {
                            "chunkId": "P2024-p2-c4",
                            "score": 0.81,
                            "snippet": "Q4b. Balance AVL tree after inserting 10, 20, 30.",
                        },
                    ],
                },
            },
            {
                "id": "evt-4",
                "agent": "Researcher",
                "tool": "web_search",
                "toolArgs": '"DS syllabus scope"',
                "status": "Retry 1",
                "duration": "2.0 s",
                "observation": "Rate limited. Waiting 2 s, then the knowledge base is the fallback.",
                "inputJson": {"query": "DS syllabus scope"},
                "outputJson": {
                    "error": "HTTP 429 Too Many Requests",
                    "fallbackTool": "lookup_knowledge_base",
                    "fallbackResult": "Matched standard university Data Structures Unit 1-5 scope.",
                },
            },
            {
                "id": "evt-5",
                "agent": "Researcher",
                "tool": "match_syllabus",
                "toolArgs": '"P2021-Q4"',
                "status": "Running",
                "duration": None,
                "observation": None,
                "inputJson": {"questionId": "P2021-Q4", "syllabusId": "SYL"},
                "outputJson": None,
            },
        ],
        "approvalRequest": {
            "id": "appr-1",
            "action": "Fetch en.wikipedia.org/wiki/AVL_tree",
            "risk": "medium",
            "reason": "The link came from an uploaded paper.",
            "status": "pending",
        },
        "askUser": {
            "id": "ask-1",
            "question": "Which year is paper_3.pdf from? It could not be detected.",
            "placeholder": "e.g. 2023",
            "answeredValue": None,
        },
        "auditLog": [
            {"id": "log-1", "time": "10:02", "text": "Plan created"},
            {"id": "log-2", "time": "10:03", "text": "URL fetch requested"},
            {"id": "log-3", "time": "10:03", "text": "Awaiting approval"},
        ],
    },
    "sourcesCatalog": {
        "src-p2022": {
            "id": "src-p2022",
            "kind": "paper",
            "kindLabel": "Uploaded paper",
            "title": "Paper_2022.pdf",
            "location": "Page 3, Question 3 (8 marks)",
            "url": None,
            "accessedAt": None,
            "snippet": "Q3. Explain AVL rotations with a suitable example.",
            "conflictNote": None,
        },
        "src-syl": {
            "id": "src-syl",
            "kind": "syllabus",
            "kindLabel": "Syllabus",
            "title": "Syllabus_DataStructures.pdf",
            "location": "Page 2, Unit 3",
            "url": None,
            "accessedAt": None,
            "snippet": "Unit 3: Trees, AVL trees, rotations.",
            "conflictNote": None,
        },
        "src-web-avl": {
            "id": "src-web-avl",
            "kind": "web",
            "kindLabel": "Web page",
            "title": "en.wikipedia.org/wiki/AVL_tree",
            "location": "Accessed Dec 18, 2026",
            "url": "https://en.wikipedia.org/wiki/AVL_tree",
            "accessedAt": "Dec 18, 2026",
            "snippet": "A self-balancing binary search tree.",
            "conflictNote": "Conflicts with Paper_2023.pdf",
        },
        "src-p2023": {
            "id": "src-p2023",
            "kind": "paper",
            "kindLabel": "Uploaded paper",
            "title": "Paper_2023.pdf",
            "location": "Page 4, Question 5 (10 marks)",
            "url": None,
            "accessedAt": None,
            "snippet": "Q5. Compare BFS and DFS traversals with time and space complexity.",
            "conflictNote": None,
        },
        "src-p2021": {
            "id": "src-p2021",
            "kind": "paper",
            "kindLabel": "Uploaded paper",
            "title": "Paper_2021.pdf",
            "location": "Page 2, Question 2 (8 marks)",
            "url": None,
            "accessedAt": None,
            "snippet": "Q2. Trace quicksort and mergesort on the given array and compare stability.",
            "conflictNote": None,
        },
        "src-kb-1": {
            "id": "src-kb-1",
            "kind": "kb",
            "kindLabel": "Knowledge base",
            "title": "CS_Core_DataStructures_KB.json",
            "location": "Entry: balanced-trees-apps",
            "url": None,
            "accessedAt": "Dec 18, 2026",
            "snippet": (
                "Balanced BSTs power ordered in-memory indexes, OS process schedulers "
                "(CFS), and prefix/dictionary structures."
            ),
            "conflictNote": None,
        },
        "src-web-2": {
            "id": "src-web-2",
            "kind": "web",
            "kindLabel": "Web page",
            "title": "docs.kernel.org/scheduler/sched-design-CFS",
            "location": "Accessed Dec 18, 2026",
            "url": "https://docs.kernel.org/scheduler/sched-design-CFS.html",
            "accessedAt": "Dec 18, 2026",
            "snippet": (
                "Time-ordered self-balancing tree maintains runnable tasks by virtual "
                "runtime for O(log n) next-task selection."
            ),
            "conflictNote": None,
        },
        "src-web-3": {
            "id": "src-web-3",
            "kind": "web",
            "kindLabel": "Web page",
            "title": "en.wikipedia.org/wiki/Spell_checker",
            "location": "Accessed Dec 18, 2026",
            "url": "https://en.wikipedia.org/wiki/Spell_checker",
            "accessedAt": "Dec 18, 2026",
            "snippet": (
                "Dictionary lookup structures keep words sorted for fast membership "
                "checks and prefix suggestions."
            ),
            "conflictNote": None,
        },
    },
    "report": {
        "subject": "Data Structures",
        "stats": {
            "papersAnalysed": 5,
            "questionsRead": 42,
            "topicsScored": 8,
            "conflictsFlagged": 2,
        },
        "summaryClaims": [
            {
                "id": "claim-sum-1",
                "text": "Trees, graphs and sorting carry the most marks and appear in most papers.",
                "claimTitle": "Trees appeared in 4 of 5 past papers.",
                "supportsCount": 2,
                "sourceIds": ["src-p2022", "src-syl", "src-web-avl"],
            },
            {
                "id": "claim-sum-2",
                "text": "Hashing is steady but lower weight. Graphs is the biggest gap between syllabus and papers.",
                "claimTitle": "Graphs is in the syllabus but missing from the 2022 paper.",
                "supportsCount": 2,
                "sourceIds": ["src-syl", "src-p2023"],
            },
        ],
        "heatmap": [
            {
                "id": "hm-trees",
                "topic": "Trees",
                "score": 92,
                "papersCount": 4,
                "totalPapers": 5,
                "sourceIds": ["src-p2022", "src-syl", "src-web-avl"],
            },
            {
                "id": "hm-graphs",
                "topic": "Graphs",
                "score": 78,
                "papersCount": 3,
                "totalPapers": 5,
                "sourceIds": ["src-p2023", "src-syl"],
            },
            {
                "id": "hm-sorting",
                "topic": "Sorting",
                "score": 71,
                "papersCount": 4,
                "totalPapers": 5,
                "sourceIds": ["src-p2021", "src-syl"],
            },
            {
                "id": "hm-hashing",
                "topic": "Hashing",
                "score": 55,
                "papersCount": 3,
                "totalPapers": 5,
                "sourceIds": ["src-syl"],
            },
            {
                "id": "hm-linked",
                "topic": "Linked lists",
                "score": 48,
                "papersCount": 2,
                "totalPapers": 5,
                "sourceIds": ["src-syl"],
            },
        ],
        "predictedQuestions": [
            {
                "id": "pq-1",
                "question": "Explain AVL rotations with an example.",
                "citationLabel": "P2022 Q3",
                "confidence": "High",
                "sourceIds": ["src-p2022", "src-syl", "src-web-avl"],
            },
            {
                "id": "pq-2",
                "question": "Compare BFS and DFS with complexity.",
                "citationLabel": "P2023 Q5",
                "confidence": "Medium",
                "sourceIds": ["src-p2023", "src-syl"],
            },
            {
                "id": "pq-3",
                "question": "Trace quicksort partitioning and analyse worst-case complexity.",
                "citationLabel": "P2021 Q2",
                "confidence": "High",
                "sourceIds": ["src-p2021", "src-syl"],
            },
        ],
        "conflicts": [
            {
                "id": "conf-1",
                "text": "Graphs is in the syllabus but missing from the 2022 paper.",
                "sourceIds": ["src-syl", "src-p2022"],
            },
            {
                "id": "conf-2",
                "text": "Paper 3 asks about heaps, which the syllabus does not list.",
                "sourceIds": ["src-p2023", "src-syl"],
            },
        ],
        "openQuestions": [
            {
                "id": "oq-1",
                "text": "Is Unit 5 optional this semester? No source says so.",
            },
            {
                "id": "oq-2",
                "text": "Is the web scope check complete? One search used the knowledge base fallback.",
            },
        ],
        "sourceCounts": {
            "papers": 5,
            "syllabus": 1,
            "web": 2,
            "kb": 1,
            "conflicts": 1,
        },
        "followUps": [],
    },
    "learnConcepts": [
        {
            "id": "avl-rotations",
            "subject": "DATA STRUCTURES",
            "unit": "TREES",
            "title": "AVL rotations",
            "examLink": "P2022 Q3, 8 marks",
            "oneLine": "An AVL tree fixes itself with small rotations after each insert, so searching stays fast.",
            "realWorldExample": {
                "isIllustrative": True,
                "text": (
                    "Picture a contacts app with 100,000 names. If names are added in "
                    "alphabetical order, a plain tree turns into a long chain and a "
                    "search can take 100,000 steps. An AVL tree rotates nodes after "
                    "each insert, so any contact is found in about 17 steps."
                ),
            },
            "applications": [
                {
                    "id": "app-1",
                    "title": "In-memory lookups",
                    "description": "Keep search fast as entries grow.",
                    "sourceLabel": "Web source 1",
                    "sourceIds": ["src-web-avl"],
                },
                {
                    "id": "app-2",
                    "title": "Scheduling",
                    "description": "Find the next free time slot quickly.",
                    "sourceLabel": "Web source 2",
                    "sourceIds": ["src-web-2"],
                },
                {
                    "id": "app-3",
                    "title": "Spell checkers",
                    "description": "Look up words in a sorted structure.",
                    "sourceLabel": "Web source 3",
                    "sourceIds": ["src-web-3"],
                },
            ],
            "checkYourself": {
                "question": "After inserting 10, 20, 30 into an AVL tree, which rotation runs?",
                "options": ["Left rotation", "Right rotation", "No rotation"],
                "correctIndex": 0,
                "explanation": (
                    "10 -> 20 -> 30 creates a right-right imbalance at node 10 "
                    "(balance factor -2), fixed by a single left rotation around 10."
                ),
            },
            "initialErrorCheck": {
                "studentAnswer": '"A BST is always balanced, so search is O(log n)."',
                "errorType": "Misconception",
                "why": "Insert order can turn a BST into a chain, so search can be O(n).",
                "fix": 'Say "a balanced BST, such as an AVL tree, guarantees O(log n)."',
                "pattern": "3rd time on this idea.",
            },
            "initialConfidence": 90,
        },
        {
            "id": "bfs-dfs",
            "subject": "DATA STRUCTURES",
            "unit": "GRAPHS",
            "title": "BFS and DFS traversal",
            "examLink": "P2023 Q5, 10 marks",
            "oneLine": (
                "BFS explores level by level using a queue; DFS goes deep first "
                "using a stack or recursion."
            ),
            "realWorldExample": {
                "isIllustrative": True,
                "text": (
                    "Think of finding the shortest metro route between two stations "
                    "(BFS visits 1-stop, then 2-stop stations) versus solving a maze by "
                    "following one corridor until a dead end before backtracking (DFS)."
                ),
            },
            "applications": [
                {
                    "id": "app-g1",
                    "title": "Social network hops",
                    "description": "Find 2nd-degree connections with BFS.",
                    "sourceLabel": "Knowledge base",
                    "sourceIds": ["src-kb-1"],
                },
                {
                    "id": "app-g2",
                    "title": "Dependency builds",
                    "description": "Detect cycles and order tasks with DFS.",
                    "sourceLabel": "Knowledge base",
                    "sourceIds": ["src-kb-1"],
                },
                {
                    "id": "app-g3",
                    "title": "Shortest unweighted path",
                    "description": "Guarantee minimum edge count via BFS.",
                    "sourceLabel": "Syllabus",
                    "sourceIds": ["src-p2023"],
                },
            ],
            "checkYourself": {
                "question": "Which traversal guarantees the shortest path in an unweighted graph?",
                "options": ["Breadth-First Search", "Depth-First Search", "Topological Sort"],
                "correctIndex": 0,
                "explanation": "BFS visits vertices in increasing order of edge distance from the source.",
            },
            "initialErrorCheck": {
                "studentAnswer": '"DFS always finds the shortest path if we start from the source."',
                "errorType": "Misconception",
                "why": "DFS can reach a goal via a long detour before exploring a direct 1-edge neighbor.",
                "fix": "Use BFS for unweighted shortest paths and Dijkstra for non-negative weighted graphs.",
                "pattern": "2nd time on graph traversals.",
            },
            "initialConfidence": 85,
        },
    ],
    "studyPlan": {
        "daysToExam": 12,
        "totalTasksCount": 31,
        "completedTasksCount": 9,
        "days": [
            {
                "id": "day-1",
                "dateLabel": "Fri, Dec 18",
                "isToday": True,
                "hoursLabel": "Today, 4 h",
                "goal": "Trees first, then start graphs.",
                "tasks": [
                    {"id": "t-1", "topic": "Trees: AVL rotations", "hours": 1.5, "done": True},
                    {"id": "t-2", "topic": "Trees: traversals", "hours": 1, "done": False},
                    {"id": "t-3", "topic": "Graphs: BFS and DFS", "hours": 1.5, "done": False},
                ],
            },
            {
                "id": "day-2",
                "dateLabel": "Sat, Dec 19",
                "isToday": False,
                "hoursLabel": "Graphs 2 h, Sorting 2 h",
                "goal": "Finish graphs, review sorting.",
                "tasks": [
                    {"id": "t-4", "topic": "Graphs: Dijkstra & MST", "hours": 2, "done": False},
                    {"id": "t-5", "topic": "Sorting: Quicksort & Mergesort", "hours": 2, "done": False},
                ],
            },
            {
                "id": "day-3",
                "dateLabel": "Sun, Dec 20",
                "isToday": False,
                "hoursLabel": "Hashing 2 h, Linked lists 1.5 h",
                "goal": "Hashing and linked lists.",
                "tasks": [
                    {"id": "t-6", "topic": "Hashing: collision chaining", "hours": 2, "done": False},
                    {"id": "t-7", "topic": "Linked lists: pointer reversal", "hours": 1.5, "done": False},
                ],
            },
            {
                "id": "day-last",
                "dateLabel": "Tue, Dec 29",
                "isToday": False,
                "hoursLabel": "Revision 3 h, Viva 1 h",
                "goal": "Full revision and a final viva.",
                "tasks": [
                    {"id": "t-8", "topic": "Full syllabus past-paper drill", "hours": 3, "done": False},
                    {"id": "t-9", "topic": "Final mock voice viva", "hours": 1, "done": False},
                ],
            },
        ],
        "focusNext": [
            {"topic": "Graphs", "tag": "Overconfident"},
            {"topic": "AVL rotations", "tag": "Forgotten 4 times"},
        ],
        "reviewToday": [
            {"concept": "AVL rotations", "minutes": 15},
            {"concept": "Dijkstra relaxation", "minutes": 10},
        ],
    },
    "viva": {
        "totalQuestions": 5,
        "initialIndex": 2,
        "questions": [
            {
                "id": "vq-1",
                "topic": "Trees",
                "citation": "Predicted: P2021 Q1, High",
                "question": "What is the worst-case height of an unbalanced BST vs an AVL tree with n nodes?",
                "modelAnswer": (
                    "An unbalanced BST can degrade to height O(n) like a linked list, "
                    "whereas an AVL tree enforces |balance factor| <= 1, bounding height to O(log n)."
                ),
                "expectedKeywords": ["o(n)", "o(log n)", "balance"],
            },
            {
                "id": "vq-2",
                "topic": "Trees",
                "citation": "Predicted: P2022 Q2, High",
                "question": "How does an AVL tree detect and restore balance after an insertion?",
                "modelAnswer": (
                    "After each insert, check balance factors up the path. A factor beyond "
                    "one triggers a left, right, or double rotation."
                ),
                "expectedKeywords": ["balance factor", "left", "right", "double rotation"],
            },
            {
                "id": "vq-3",
                "topic": "Trees",
                "citation": "Predicted: P2022 Q3, High",
                "question": "Explain how an AVL tree stays balanced after inserting 10, 20 and 30.",
                "modelAnswer": (
                    "Inserting 10, 20, 30 creates a right-right chain with balance factor -2 "
                    "at 10. A single left rotation around 10 makes 20 the root with 10 on "
                    "the left and 30 on the right."
                ),
                "expectedKeywords": ["left rotation", "balance factor", "20", "-2"],
            },
            {
                "id": "vq-4",
                "topic": "Graphs",
                "citation": "Predicted: P2023 Q5, Medium",
                "question": "Compare the time complexity and space trade-off between BFS and DFS on an adjacency list.",
                "modelAnswer": (
                    "Both run in O(V + E) time. BFS uses O(V) queue space for the widest "
                    "level; DFS uses O(V) stack space proportional to max depth."
                ),
                "expectedKeywords": ["v + e", "queue", "stack", "o(v)"],
            },
            {
                "id": "vq-5",
                "topic": "Sorting",
                "citation": "Predicted: P2021 Q2, High",
                "question": "When does Quicksort hit O(n^2) time and how do we prevent it?",
                "modelAnswer": (
                    "Quicksort hits O(n^2) when pivots are consistently min or max elements, "
                    "such as already-sorted input with first-element pivot. Randomized or "
                    "median-of-three pivot selection avoids this."
                ),
                "expectedKeywords": ["pivot", "sorted", "randomized", "median"],
            },
        ],
        "initialAttempts": [
            {
                "questionIndex": 0,
                "score": 8,
                "confidence": 75,
                "good": "You contrasted O(n) chain height with O(log n) AVL height.",
                "missing": "Mention the exact |bf| <= 1 invariant.",
                "modelAnswer": (
                    "An unbalanced BST can degrade to O(n), while an AVL tree enforces "
                    "|bf| <= 1 for O(log n)."
                ),
                "errorType": "Incomplete reasoning",
            },
            {
                "questionIndex": 1,
                "score": 7,
                "confidence": 80,
                "good": "You named the balance factor.",
                "missing": "The four rotation cases.",
                "modelAnswer": (
                    "After each insert, check balance factors up the path. A factor beyond "
                    "one triggers a left, right, or double rotation."
                ),
                "errorType": "Incomplete reasoning",
            },
        ],
        "initialDraftTranscript": (
            '"An AVL tree checks the balance factor after every insert, and when it '
            'goes past one it does a rotation..."'
        ),
    },
    "progress": {
        "readiness": {
            "overall": 62,
            "planWeight": 40,
            "vivaWeight": 40,
            "coverageWeight": 20,
            "planCompletionPct": 29,
            "vivaAvgPct": 75,
            "coveragePct": 100,
        },
        "topicsMastered": [
            {"topic": "Stacks, queues", "score": 94},
            {"topic": "Linked lists", "score": 91},
            {"topic": "Sorting", "score": 88},
            {"topic": "Recursion", "score": 87},
            {"topic": "Arrays", "score": 86},
        ],
        "totalTopicsCount": 9,
        "repeatedlyForgotten": [
            {"concept": "AVL rotations", "lastMissed": "2 days ago", "times": 4},
            {"concept": "Dijkstra relaxation step", "lastMissed": "5 days ago", "times": 3},
            {"concept": "Hash collision chaining", "lastMissed": "6 days ago", "times": 3},
            {"concept": "Heap sift-down", "lastMissed": "9 days ago", "times": 2},
        ],
        "mistakes": {
            "total": 24,
            "mostRepeated": "AVL rotation direction.",
            "byType": [
                {"type": "Misconception", "count": 9},
                {"type": "Memory lapse", "count": 7},
                {"type": "Incomplete", "count": 5},
                {"type": "Careless slip", "count": 3},
            ],
        },
        "quizPerformance": [
            {"label": "Q1", "score": 52},
            {"label": "Q2", "score": 58},
            {"label": "Q3", "score": 61},
            {"label": "Q4", "score": 70},
            {"label": "Q5", "score": 66},
            {"label": "Q6", "score": 78},
        ],
        "timeSpent": {
            "totalHours": 12.5,
            "bestDay": "Saturday",
            "days": [
                {"day": "Mon", "hours": 1.4, "isBest": False},
                {"day": "Tue", "hours": 1.9, "isBest": False},
                {"day": "Wed", "hours": 0.5, "isBest": False},
                {"day": "Thu", "hours": 2.4, "isBest": False},
                {"day": "Fri", "hours": 1.0, "isBest": False},
                {"day": "Sat", "hours": 3.3, "isBest": True},
                {"day": "Sun", "hours": 2.0, "isBest": False},
            ],
        },
        "confidenceVsPerformance": {
            "callout": "Overconfident on Graphs: 85% sure, 52% correct.",
            "topics": [
                {"topic": "Trees", "confidence": 78, "actual": 74},
                {"topic": "Graphs", "confidence": 85, "actual": 52},
                {"topic": "Sorting", "confidence": 64, "actual": 78},
                {"topic": "Hashing", "confidence": 70, "actual": 65},
            ],
        },
    },
}


@router.get("/sample", response_model=SampleDataResponse)
def get_sample_data() -> dict:
    """Return preseeded Data Structures sample data without requiring an AI API key."""
    return SAMPLE_PAYLOAD
