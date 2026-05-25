// Shape of one persona record as returned by GET /api/react in the
// `agents` array. The backend trims the full Nemotron persona down to
// only the fields the UI renders, plus the LLM-derived score+quote and
// the server-side bucket assignments (incomeBracket/occupationCategory/
// ethnicity) so the frontend never has to classify.
export interface Agent {
  id: string;
  name: string;
  gender: 'Male' | 'Female';
  age: number;
  ageGroup: '18-24' | '25-34' | '35-44' | '45-54' | '55-64' | '65+';
  education: 'High School or less' | 'Some College / Associate' | 'Bachelor\'s Degree' | 'Postgraduate / Advanced';
  occupation: string;
  state: string;
  region: 'Northeast' | 'Midwest' | 'South' | 'West';
  city: string;
  maritalStatus: 'Single' | 'Married' | 'Divorced' | 'Widowed' | 'Separated';
  persona: string;
  incomeBracket: 'Under $25K' | '$25K-$50K' | '$50K-$100K' | '$100K-$150K' | '$150K+';
  occupationCategory:
    | 'Professional / Technical'
    | 'Management / Business'
    | 'Service'
    | 'Sales / Office'
    | 'Trades / Construction / Maintenance'
    | 'Production / Transport'
    | 'Not in Workforce / Retired';
  ethnicity:
    | 'White'
    | 'Black / African-American'
    | 'Hispanic / Latino'
    | 'Asian / Pacific Islander'
    | 'Native American'
    | 'Multiracial / Other';
  score: number;
  quote: string;
}

export interface DimensionEvaluation {
  score: number; // -100 (oppose) … +100 (favor)
  concerns: string[];
  benefits: string[];
}

export interface VerbatimQuote {
  name: string;
  age: number;
  gender: 'Male' | 'Female';
  maritalStatus: string;
  occupation: string;
  state: string;
  sentiment: number;
  quote: string;
}

export interface EvaluationResult {
  pitch: string;
  tagline: string;
  category: string;
  synthesis: {
    overallScore: number;
    summary: string;
    keyTakeaway: string;
    winners: string;
    losers: string;
  };
  ageGroup: Record<Agent['ageGroup'], DimensionEvaluation>;
  education: Record<Agent['education'], DimensionEvaluation>;
  region: Record<Agent['region'], DimensionEvaluation>;
  gender: Record<Agent['gender'], DimensionEvaluation>;
  maritalStatus: Record<Agent['maritalStatus'], DimensionEvaluation>;
  income: Record<Agent['incomeBracket'], DimensionEvaluation>;
  occupationCategory: Record<Agent['occupationCategory'], DimensionEvaluation>;
  ethnicity: Record<Agent['ethnicity'], DimensionEvaluation>;
  verbatims: VerbatimQuote[];
}

export interface ReactionResponse {
  pitch: string;
  result: EvaluationResult;
  agents: Agent[];
}

export interface MetaResponse {
  totalAgents: number;
  maxAgentsPerRequest: number;
}
