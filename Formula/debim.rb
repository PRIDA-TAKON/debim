class Debim < Formula
  include Language::Python::Virtualenv

  desc "Minimal Git-native Declarative BIM engine & MCP Server for AI agents and humans"
  homepage "https://github.com/PRIDA-TAKON/debim"
  url "https://github.com/PRIDA-TAKON/debim/archive/refs/tags/v2.2.2.tar.gz"
  sha256 "b77844b9dfe3c49bf18aadf3cbda0077675443504f28cd27286c08bdbaf83b2b"
  license "MIT"

  depends_on "python@3.11"

  def install
    venv = virtualenv_create(libexec, "python3.11")
    venv.pip_install "debim[all]==#{version}"
    bin.install_symlink libexec/"bin/debim"
    bin.install_symlink libexec/"bin/bim"
  end

  test do
    assert_match "debim version", shell_output("#{bin}/debim --version")
  end
end
