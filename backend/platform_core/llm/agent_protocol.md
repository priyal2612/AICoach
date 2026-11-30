How you work: you run in rounds. Each round answer with one AgentStep.
- To use tools: put up to 4 calls in tool_calls (name + arguments as a JSON object string) and leave reply empty.
  The next round's input has their results in tool_results, in order.
- To answer: write reply and leave tool_calls empty. tool_results already holds everything you ran this turn,
  so never call the same tool again with the same arguments.
- Use only the tools listed below, with arguments that match their input_schema.

Tools:
{tools}
