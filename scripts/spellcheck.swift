// Reads lowercase words, one per line, and prints each misspelling with the
// checker's suggestions, best first: word<TAB>suggestion|suggestion|...
import AppKit

let checker = NSSpellChecker.shared

func isWord(_ word: String, _ language: String) -> Bool {
    checker.checkSpelling(of: word, startingAt: 0, language: language, wrap: false,
                          inSpellDocumentWithTag: 0, wordCount: nil).location == NSNotFound
}

while let word = readLine() {
    // British spellings and names typed in lowercase (december) aren't mistakes.
    if isWord(word, "en_US") || isWord(word, "en_GB") || isWord(word.capitalized, "en_US") { continue }
    let range = NSRange(location: 0, length: (word as NSString).length)
    var suggestions = checker.guesses(forWordRange: range, in: word, language: "en_US",
                                      inSpellDocumentWithTag: 0) ?? []
    if let correction = checker.correction(forWordRange: range, in: word, language: "en_US",
                                           inSpellDocumentWithTag: 0) {
        suggestions.insert(correction, at: 0)
    }
    // Nor is brand casing (ios for iOS).
    if suggestions.contains(where: { $0.lowercased() == word }) { continue }
    print("\(word)\t\(suggestions.prefix(7).joined(separator: "|"))")
}
